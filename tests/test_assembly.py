"""Интеграционные проверки ПР8 на PostgreSQL.

Запуск: DB_NAME=lego_lab8_test python -m unittest discover -s tests -v
База должна быть выделена для тестов (имя оканчивается на _test). Каждый тест
работает внутри откатываемой транзакции; рабочая БД проекта не используется.
"""
import asyncio
import os
import unittest
from copy import deepcopy
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

import assembly_api
import config_api
import main
from assembly_models import AssemblyConfiguration, AssemblyRule
from assembly_seed import load_assembly_test_data
from assembly_service import assembly_service as svc, effective_parameters
from config_models import Order, OrderItem
from config_service import ConfigError, config_service
from models import BOMItem, Parameter, ParameterValue, Product, Subject


class AssemblyIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("DB_NAME", "").endswith("_test"):
            raise RuntimeError("Укажите DB_NAME отдельной тестовой PostgreSQL, оканчивающееся на _test")
        asyncio.run(main.startup_event())
        with main.SessionLocal() as db:
            load_assembly_test_data(db)

    def setUp(self):
        self.connection = main.engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(bind=self.connection, join_transaction_mode="create_savepoint")

        def dependency():
            yield self.db

        main.app.dependency_overrides[assembly_api.get_db] = dependency
        main.app.dependency_overrides[config_api.get_db] = dependency
        main.app.dependency_overrides[main.get_db] = dependency
        self.client = TestClient(main.app)
        self.tid = svc.templates(self.db)[0]["id"]
        self.card = svc.card(self.db, self.tid)
        self.products = {p.артикул: p for p in self.db.query(Product).filter(Product.артикул.like("LAB8-%"))}

    @classmethod
    def tearDownClass(cls):
        main.engine.dispose()

    def tearDown(self):
        self.client.close()
        main.app.dependency_overrides.clear()
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def post(self, suffix, body=None, status=200):
        response = self.client.post(f"/assembly/templates/{self.tid}/{suffix}", json=body or {})
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def definition(self):
        return {"изделие_id": self.card["изделие"]["id"], "описание": self.card["описание"],
                "места": [{k: v for k, v in s.items() if k != "id"} for s in self.card["места"]],
                "правила": [{k: v for k, v in r.items() if k != "id"} for r in self.card["правила"]]}

    def test_default_configuration_and_nested_bom(self):
        report = self.post("specification", {"количество": 3})
        self.assertTrue(report["готово"])
        totals = {r["изделие_id"]: r["количество"] for r in report["ведомость"]}
        self.assertEqual(totals[self.products["LAB8-HUB"].id], 12)
        self.assertEqual(totals[self.products["LAB8-TIRE"].id], 12)
        self.assertNotIn(self.products["LAB8-WHEEL"].id, totals)
        self.assertEqual(report["стоимость"], 1050)
        self.assertEqual(len(report["дерево"]["children"][1]["children"]), 2)

    def test_conflicts_explain_both_components_and_actual_values(self):
        report = self.post("check", {"выбор": {"колеса": self.products["LAB8-WHEEL-BAD"].id}})
        self.assertFalse(report["готово"])
        failed = [r for r in report["проверки"] if r["статус"] == "НАРУШЕНО"]
        self.assertEqual(len(failed), 3)
        geometry = failed[0]
        self.assertEqual(len(geometry["компоненты"]), 2)
        self.assertEqual(geometry["значения"]["колеса.п8_диаметр"], 6)
        self.assertTrue(geometry["рекомендация"])

    def test_enum_and_optional_component_rules(self):
        bad = self.post("check", {"выбор": {"шасси": self.products["LAB8-CHASSIS-METAL"].id}})
        self.assertIn("Материал шасси", [r["наименование"] for r in bad["проверки"] if r["статус"] == "НАРУШЕНО"])
        bad = self.post("check", {"выбор": {"кузов": self.products["LAB8-BODY-RED"].id}})
        self.assertFalse(bad["готово"])
        good = self.post("check", {"выбор": {"кузов": self.products["LAB8-BODY"].id}})
        self.assertTrue(good["готово"])
        self.assertTrue(all(r["статус"] == "ВЫПОЛНЕНО" for r in good["проверки"]))

    def test_partial_missing_required_and_explicit_null(self):
        report = self.post("check", {"выбор": {"колеса": None}, "частичная": True})
        self.assertTrue(report["допустимо"])
        self.assertFalse(report["готово"])
        self.assertIn("ОЖИДАНИЕ", [r["статус"] for r in report["проверки"]])
        full = self.post("check", {"выбор": {"колеса": None}})
        self.assertFalse(full["допустимо"])
        self.post("configurations", {"выбор": {"колеса": None}}, 400)

    def test_wrong_class_and_unknown_slot(self):
        report = self.post("check", {"выбор": {"колеса": self.products["LAB8-CHASSIS"].id, "лишнее": 1}})
        self.assertFalse(report["готово"])
        self.assertEqual(len(report["ошибки"]), 2)

    def test_inheritance_override_and_invalid_fixed_value(self):
        chassis = self.products["LAB8-CHASSIS"]
        params = effective_parameters(self.db, chassis.класс_id)
        mass = next(pc for pc in params.values() if pc.parameter.обозначение == "п8_масса")
        diameter = next(pc for pc in params.values() if pc.parameter.обозначение == "п8_диаметр")
        self.assertEqual(mass.макс_значение, 80)
        self.assertNotEqual(diameter.класс_id, chassis.класс_id)
        value = self.db.query(ParameterValue).filter_by(изделие_id=chassis.id, параметр_класса_id=mass.id).one()
        value.значение_число = 90
        self.db.flush()
        report = self.post("check")
        self.assertFalse(report["готово"])
        self.assertTrue(any("больше 80" in e for e in report["ошибки"]))

    def test_root_parameter_range_and_nonfinite(self):
        pid = next(p["id"] for p in self.card["параметры"] if p["обозначение"] == "п8_масса")
        for value in [-1, "NaN", "Infinity", True, "abc"]:
            with self.subTest(value=value):
                self.assertFalse(self.post("check", {"значения": {str(pid): value}})["готово"])
        self.post("specification", {"количество": -1}, 422)
        self.post("specification", {"количество": "Infinity"}, 422)

    def test_template_update_is_atomic_for_invalid_rule(self):
        definition = self.definition()
        definition["правила"][0]["выражение"] = "колеса.нет_параметра > 0"
        response = self.client.put(f"/assembly/templates/{self.tid}", json=definition)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(svc.card(self.db, self.tid), self.card)
        definition = self.definition()
        definition["описание"] = "Обновлено"
        response = self.client.put(f"/assembly/templates/{self.tid}", json=definition)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["описание"], "Обновлено")
        self.assertTrue(self.post("check")["готово"])

    def test_lab7_cannot_bypass_assembly_component_validation(self):
        root_id = self.card["изделие"]["id"]
        self.assertNotIn(root_id, [t["id"] for t in self.client.get('/cfg/templates').json()])
        response = self.client.post(f"/cfg/templates/{root_id}/variants", json={"значения": {}})
        self.assertEqual(response.status_code, 400, response.text)
        self.assertIn("конструктор сборок ПР8", response.json()["detail"])

    def test_library_search_is_open_and_filters_parameters(self):
        path = f"/assembly/templates/{self.tid}/components/колеса"
        items = self.client.get(path).json()
        self.assertEqual(len(items), 2)
        pid = self.db.query(Parameter).filter_by(обозначение="п8_диаметр").one().id
        filtered = self.client.post(path + "/search", json={"параметры": {str(pid): 4.8}}).json()
        self.assertEqual([r["id"] for r in filtered], [self.products["LAB8-WHEEL"].id])
        source = self.products["LAB8-WHEEL"]
        new = Product(класс_id=source.класс_id, наименование="Новое колесо", артикул="TEST-OPEN-LIBRARY",
                      ед_изм_id=source.ед_изм_id)
        self.db.add(new)
        self.db.flush()
        for value in source.parameter_values:
            self.db.add(ParameterValue(изделие_id=new.id, параметр_класса_id=value.параметр_класса_id,
                                       значение_число=value.значение_число, значение_строка=value.значение_строка,
                                       значение_перечисление_id=value.значение_перечисление_id))
        self.db.flush()
        self.assertIn(new.id, [p["id"] for p in self.client.get(path).json()])

    def test_save_assembly_order_snapshot_and_legacy_bom(self):
        customer = self.db.query(Subject).filter(Subject.инн.isnot(None)).first()
        order = Order(номер="TEST-LAB8-ORDER", заказчик_id=customer.id, статус="ЧЕРНОВИК")
        self.db.add(order)
        self.db.flush()
        report = self.post("configurations", {"заказ_id": order.id, "количество": 2})
        variant = self.db.get(Product, report["изделие_id"])
        self.assertEqual(variant.вид_конфигурации, "ВАРИАНТ")
        self.assertEqual(variant.тип_изделия, "УЗЕЛ")
        self.assertEqual(variant.шаблон_id, self.card["изделие"]["id"])
        item = self.db.get(OrderItem, report["позиция_заказа_id"])
        self.assertEqual(item.количество, 2)
        self.assertEqual(item.цена, 350)
        snapshot = self.client.get(f"/assembly/configurations/{variant.id}").json()
        self.assertTrue(snapshot["снимок"]["готово"])
        rows = self.db.execute(text("SELECT * FROM calc_bom(:p, 2.0::float8, NULL::integer)"), {"p": variant.id}).mappings().all()
        self.assertTrue(any(r["компонент_id"] == self.products["LAB8-TIRE"].id and r["сводная_норма"] == 8 for r in rows))
        response = self.client.delete(f"/assembly/templates/{self.tid}")
        self.assertEqual(response.status_code, 400)

    def test_invalid_configuration_and_agreed_order_do_not_create_variants(self):
        before = self.db.query(Product).count()
        self.post("configurations", {"выбор": {"колеса": self.products["LAB8-WHEEL-BAD"].id}}, 400)
        self.assertEqual(self.db.query(Product).count(), before)
        customer = self.db.query(Subject).first()
        order = Order(номер="TEST-LAB8-AGREED", заказчик_id=customer.id, статус="СОГЛАСОВАН")
        self.db.add(order)
        self.db.flush()
        self.post("configurations", {"заказ_id": order.id}, 400)
        self.assertEqual(self.db.query(Product).count(), before)

    def test_late_order_write_failure_rolls_back_variant_bom_and_snapshot(self):
        order = self.db.query(Order).filter_by(статус="ЧЕРНОВИК").first()
        before = tuple(self.db.query(model).count() for model in (Product, BOMItem, AssemblyConfiguration))
        execute = self.connection.execute

        def fail_order(statement, *args, **kwargs):
            if "SELECT assembly_add_to_order" in str(statement):
                raise IntegrityError(str(statement), {}, Exception("Имитированный отказ записи заказа"))
            return execute(statement, *args, **kwargs)

        with patch.object(self.connection, "execute", side_effect=fail_order):
            self.post("configurations", {"заказ_id": order.id}, 400)
        after = tuple(self.db.query(model).count() for model in (Product, BOMItem, AssemblyConfiguration))
        self.assertEqual(before, after)

    def test_cyclic_bom_is_rejected(self):
        wheel = self.products["LAB8-WHEEL"]
        hub = self.products["LAB8-HUB"]
        self.db.add(BOMItem(изделие_id=hub.id, компонент_id=wheel.id, расход=1, для_количества=1,
                           ед_изм_id=wheel.ед_изм_id, флаг_базы=True, вид_позиции="БАЗА"))
        self.db.flush()
        self.post("specification", status=400)

    def test_repeated_component_in_slots_is_aggregated(self):
        definition = self.definition()
        second = deepcopy(definition["места"][1])
        second.update(код="запаска", наименование="Запасное колесо", количество=1)
        definition["места"].append(second)
        response = self.client.put(f"/assembly/templates/{self.tid}", json=definition)
        self.assertEqual(response.status_code, 200, response.text)
        report = self.post("configurations")
        positions = self.db.query(BOMItem).filter_by(изделие_id=report["изделие_id"]).all()
        wheel_rows = [p for p in positions if p.компонент_id == self.products["LAB8-WHEEL"].id]
        self.assertEqual(len(wheel_rows), 1)
        self.assertEqual(wheel_rows[0].расход, 5)

    def test_division_by_zero_is_diagnostic(self):
        rule = AssemblyRule(шаблон_id=self.tid, наименование="Деление", выражение="колеса.п8_масса / 0 > 1",
                            сообщение="Проверка")
        self.db.add(rule)
        self.db.flush()
        report = self.post("check")
        row = report["проверки"][-1]
        self.assertEqual(row["статус"], "ОШИБКА")
        self.assertIn("Деление на ноль", row["сообщение"])

    def test_custom_function_from_lab7(self):
        definition = self.definition()
        definition["правила"].append(dict(наименование="Библиотека ПР7", выражение="BETWEEN(колеса.п8_масса, 1, 20)",
                                           сообщение="Масса вне диапазона", активно=True))
        response = self.client.put(f"/assembly/templates/{self.tid}", json=definition)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(self.post("check")["готово"])
        functions = self.client.get('/cfg/functions').json()
        between = next(f for f in functions if f["обозначение"] == "BETWEEN")
        self.assertGreater(between["вызовов"], 0)
        response = self.client.delete(f'/cfg/functions/{between["id"]}')
        self.assertEqual(response.status_code, 400)
        self.assertIn("ПР8", response.json()["detail"])

    def test_demo_seed_is_idempotent(self):
        before = (self.db.query(Product).count(), self.db.query(ParameterValue).count(), len(svc.templates(self.db)))
        load_assembly_test_data(self.db)
        after = (self.db.query(Product).count(), self.db.query(ParameterValue).count(), len(svc.templates(self.db)))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
