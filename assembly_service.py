"""ПР8: выбор компонентов из открытого справочника и проверка совместимости.

Правила используют Интерпретатор ПР7. Ссылки вида «шасси.диаметр» связываются
с параметрами конкретных выбранных изделий, а «изделие.нагрузка» — со сборкой.
Проверка не пишет в БД. Создание варианта, BOM и позиции заказа — одна транзакция.
"""
import math
import re
from collections import defaultdict
from uuid import uuid4

from sqlalchemy import text

from assembly_models import AssemblyConfiguration, AssemblyRule, AssemblySlot, AssemblyTemplate
from config_models import Order, OrderItem, ProductConstraint
from config_service import (CallExpr, ConfigError, Library, Parser, T_BOOL,
                            config_service)
from models import (BOMItem, Classificator, EnumValue, Parameter, ParameterClass,
                    ParameterValue, Product, UnitOfMeasure)


# Строковые литералы защищены от подстановки ссылок, в том числе с точками.
REFERENCES = re.compile(r"'[^']*'|\"[^\"]*\"|«[^»]*»|(?P<ref>[^\W\d]\w*\.[^\W\d]\w*)", re.UNICODE)
IDENTIFIER = re.compile(r"[^\W\d]\w*\Z", re.UNICODE)


def lineage(db, class_id):
    """От ближайшего класса к корню; цикл классификатора — ошибка данных."""
    result = []
    while class_id is not None:
        if class_id in result:
            raise ConfigError("Цикл в классификаторе изделий")
        node = db.get(Classificator, class_id)
        if not node:
            raise ConfigError("Класс изделия не найден")
        result.append(class_id)
        class_id = node.родительский_id
    return result


def effective_parameters(db, class_id):
    """Переопределение параметра в дочернем классе заменяет родительское описание."""
    result = {}
    for cid in lineage(db, class_id):
        for pc in db.query(ParameterClass).filter_by(класс_id=cid).order_by(ParameterClass.id):
            result.setdefault(pc.параметр_id, pc)
    return result


def finite_number(value, label, positive=False):
    try:
        if isinstance(value, bool):
            raise ValueError()
        number = float(value)
        if not math.isfinite(number) or (positive and number <= 0):
            raise ValueError()
        return number
    except (ValueError, TypeError, OverflowError):
        raise ConfigError(f"{label}: требуется {'положительное ' if positive else ''}конечное число")


class AssemblyService:
    def template(self, db, template_id):
        template = db.get(AssemblyTemplate, template_id)
        if not template:
            raise ConfigError("Шаблон сборки не найден")
        return template

    def parameters(self, db, class_id):
        out = []
        for pid, pc in effective_parameters(db, class_id).items():
            p = pc.parameter
            out.append({"id": pid, "обозначение": p.обозначение, "полное_имя": p.полное_имя,
                        "тип": p.тип_параметра, "ед_изм": p.единица_измерения,
                        "группа": pc.группа, "мин": pc.мин_значение, "макс": pc.макс_значение,
                        "обязательный": bool(pc.обязательный), "по_умолчанию": pc.значение_по_умолчанию,
                        "значения": [{"id": v.id, "value": v.value} for v in db.query(EnumValue)
                                     .filter_by(enumeration_id=p.перечисление_id).all()]
                        if p.перечисление_id else []})
        return out

    def product_json(self, p):
        return {"id": p.id, "наименование": p.наименование, "артикул": p.артикул,
                "класс_id": p.класс_id, "цена": p.цена or 0}

    def templates(self, db):
        return [{**self.product_json(db.get(Product, t.изделие_id)),
                 "id": t.id, "изделие_id": t.изделие_id, "мест": len(t.slots), "правил": len(t.rules)}
                for t in db.query(AssemblyTemplate).order_by(AssemblyTemplate.id)]

    def card(self, db, template_id):
        t = self.template(db, template_id)
        p = db.get(Product, t.изделие_id)
        return {"id": t.id, "изделие": self.product_json(p), "описание": t.описание,
                "параметры": self.parameters(db, p.класс_id),
                "места": [{"id": s.id, "код": s.код, "наименование": s.наименование,
                           "класс_id": s.класс_id, "обязательное": s.обязательное,
                           "количество": s.количество, "по_умолчанию_id": s.по_умолчанию_id}
                          for s in t.slots],
                "правила": [{"id": r.id, "наименование": r.наименование, "выражение": r.выражение,
                             "сообщение": r.сообщение, "рекомендация": r.рекомендация,
                             "активно": r.активно} for r in t.rules]}

    def save_template(self, db, data, template_id=None):
        """Полное описание шаблона; уже созданные конфигурации сохраняют свой снимок."""
        p = db.get(Product, data["изделие_id"])
        if not p or p.вид_конфигурации != "ТИПОВОЕ":
            raise ConfigError("Для шаблона выберите типовое изделие с конфигуратором")
        if db.query(Classificator).filter_by(родительский_id=p.класс_id).first():
            raise ConfigError("Шаблон должен принадлежать терминальному классу")
        codes = set()
        t = self.template(db, template_id) if template_id else AssemblyTemplate()
        if template_id and t.изделие_id != p.id:
            raise ConfigError("Нельзя сменить изделие существующего шаблона")
        slots = []
        for raw in data["места"]:
            code = raw["код"].strip().lower()
            if not IDENTIFIER.fullmatch(code) or code == "изделие" or code in codes:
                raise ConfigError("Коды мест должны быть уникальными идентификаторами; «изделие» зарезервировано")
            codes.add(code)
            lineage(db, raw["класс_id"])
            slot = AssemblySlot(**{**raw, "код": code})
            slot.количество = finite_number(slot.количество, "Количество в месте", positive=True)
            if slot.по_умолчанию_id:
                self.component(db, slot, slot.по_умолчанию_id, p.id)
            slots.append(slot)
        if not slots:
            raise ConfigError("Добавьте хотя бы одно место компонента")
        # Компилируем до изменения ORM: ошибочное правило не меняет шаблон.
        lib = Library(db)
        for r in data["правила"]:
            self.compile(db, p, slots, r["выражение"], lib)
        t.изделие_id, t.описание = p.id, data.get("описание")
        if template_id:
            t.slots.clear()
            t.rules.clear()
            db.flush()  # освободить уникальные коды перед повторной вставкой
        t.slots = slots
        t.rules = [AssemblyRule(**r) for r in data["правила"]]
        db.add(t)
        db.commit()
        return self.card(db, t.id)

    def delete_template(self, db, template_id):
        t = self.template(db, template_id)
        if db.query(AssemblyConfiguration).filter_by(шаблон_id=t.id).first():
            raise ConfigError("По шаблону уже созданы сборки; его можно редактировать")
        db.delete(t)
        db.commit()
        return {"success": True}

    def component(self, db, slot, product_id, root_id):
        p = db.get(Product, product_id)
        if not p or p.вид_конфигурации == "ТИПОВОЕ" or p.id == root_id:
            raise ConfigError(f"{slot.код}: выберите готовый компонент или вариант исполнения")
        if slot.класс_id not in lineage(db, p.класс_id):
            raise ConfigError(f"{slot.код}: компонент «{p.наименование}» принадлежит другому классу")
        return p

    def library(self, db, template_id, code, search="", filters=None):
        t = self.template(db, template_id)
        slot = next((s for s in t.slots if s.код == code), None)
        if not slot:
            raise ConfigError("Место компонента не найдено")
        result = []
        for p in db.query(Product).filter(Product.вид_конфигурации != "ТИПОВОЕ").order_by(Product.id):
            if p.id == t.изделие_id or slot.класс_id not in lineage(db, p.класс_id):
                continue
            if search.casefold() not in f"{p.наименование} {p.артикул or ''}".casefold():
                continue
            values, errors = self.values(db, p)
            if errors:
                continue
            if any(values.get(str(pid)) != v for pid, v in (filters or {}).items()):
                continue
            result.append({**self.product_json(p), "значения": values})
        return result

    def values(self, db, product, supplied=None):
        params = effective_parameters(db, product.класс_id)
        raw = {}
        # Значение ближайшего переопределения приоритетнее значения предка.
        distance = {cid: i for i, cid in enumerate(lineage(db, product.класс_id))}
        stored = db.query(ParameterValue).filter_by(изделие_id=product.id).all()
        stored.sort(key=lambda v: distance.get(v.parameter_class.класс_id, 10**6), reverse=True)
        for v in stored:
            pc = v.parameter_class
            if pc.класс_id not in distance:
                continue
            raw[str(pc.параметр_id)] = next((x for x in (v.значение_число, v.значение_строка,
                                                       v.значение_перечисление_id) if x is not None), None)
        raw.update({str(k): v for k, v in (supplied or {}).items()})
        errors, result = [], {}
        for key in raw.keys() - {str(pid) for pid in params}:
            errors.append(f"Неизвестный параметр {key}")
        for pid, pc in params.items():
            key, p = str(pid), pc.parameter
            value = raw.get(key, pc.значение_по_умолчанию)
            if value is None or value == "":
                if pc.обязательный:
                    errors.append(f"{p.обозначение}: обязательный параметр не заполнен")
                continue
            try:
                if p.тип_параметра in ("INTEGER", "REAL"):
                    value = finite_number(value, p.обозначение)
                    if p.тип_параметра == "INTEGER" and not value.is_integer():
                        raise ConfigError(f"{p.обозначение}: требуется целое число")
                    if pc.мин_значение is not None and value < pc.мин_значение:
                        raise ConfigError(f"{p.обозначение}: значение меньше {pc.мин_значение}")
                    if pc.макс_значение is not None and value > pc.макс_значение:
                        raise ConfigError(f"{p.обозначение}: значение больше {pc.макс_значение}")
                elif p.тип_параметра == "ENUM":
                    number = finite_number(value, p.обозначение)
                    ev = db.get(EnumValue, int(number)) if number.is_integer() else None
                    if not ev or ev.enumeration_id != p.перечисление_id:
                        raise ConfigError(f"{p.обозначение}: значение не из нужного перечисления")
                    value = ev.id
                elif p.тип_параметра == "STRING":
                    if not isinstance(value, str):
                        raise ConfigError(f"{p.обозначение}: требуется строка")
                else:
                    raise ConfigError(f"{p.обозначение}: тип {p.тип_параметра} не поддержан конструктором")
                result[key] = value
            except ConfigError as e:
                errors.append(str(e))
        return result, errors

    def compile(self, db, root, slots, source, lib=None):
        """Связывание квалифицированных параметров с терминалами Интерпретатора ПР7."""
        sources = {"изделие": root.класс_id, **{s.код: s.класс_id for s in slots}}
        refs, names = {}, {}

        def substitute(match):
            ref = match.group("ref")
            if ref is None:
                return match.group()
            code, symbol = ref.lower().split(".")
            if code not in sources:
                raise ConfigError(f"Неизвестное место компонента «{code}»")
            pc = next((pc for pc in effective_parameters(db, sources[code]).values()
                       if pc.parameter.обозначение.lower() == symbol), None)
            if not pc:
                raise ConfigError(f"У места «{code}» нет параметра «{symbol}»")
            alias = f"assemblyref{len(refs)}"
            p = pc.parameter
            refs[alias] = (code, p.id)
            names[alias] = {"id": alias, "обозначение": ref, "тип": p.тип_параметра,
                            "перечисление_id": p.перечисление_id, "полное_имя": p.полное_имя}
            return alias

        translated = REFERENCES.sub(substitute, source)
        enums = {eid: {label.lower(): (i, label) for i, label in vals}
                 for eid, vals in config_service._enum_values(db).items()}
        expression = Parser(translated, lib or Library(db), names, enums).parse()
        if not isinstance(expression, CallExpr) or expression.type_name() != T_BOOL:
            raise ConfigError("Правило совместимости должно возвращать логическое значение")
        return expression, refs

    def function_counts(self, db):
        """Входящие вызовы из правил ПР8 для библиотеки и защиты удаления ПР7."""
        counts = defaultdict(int)
        lib = Library(db)

        def visit(expression):
            if isinstance(expression, CallExpr):
                counts[expression.f["id"]] += 1
                for arg in expression.args:
                    visit(arg)

        for t in db.query(AssemblyTemplate):
            root = db.get(Product, t.изделие_id)
            for rule in t.rules:
                expression, _ = self.compile(db, root, t.slots, rule.выражение, lib)
                visit(expression)
        return counts

    def check(self, db, template_id, choices, supplied=None, partial=False):
        t = self.template(db, template_id)
        root = db.get(Product, t.изделие_id)
        chosen = {}
        errors, checks = [], []
        unknown = choices.keys() - {s.код for s in t.slots}
        errors.extend(f"Неизвестное место «{s}»" for s in sorted(unknown))
        values, root_errors = self.values(db, root, supplied)
        errors.extend(f"Сборка: {e}" for e in root_errors)
        contexts = {"изделие": values}
        pending = False
        for s in t.slots:
            # Отсутствующий ключ использует подбор по умолчанию, null явно снимает выбор.
            pid = choices.get(s.код, s.по_умолчанию_id)
            if pid is None:
                if s.обязательное:
                    checks.append({"наименование": s.наименование, "статус": "ОЖИДАНИЕ",
                                   "сообщение": "Выберите обязательный компонент", "компоненты": [s.код]})
                    pending = True
                continue
            try:
                component = self.component(db, s, pid, root.id)
                chosen[s.код] = component
                vals, issues = self.values(db, component)
                contexts[s.код] = vals
                errors.extend(f"{s.код}: {e}" for e in issues)
            except ConfigError as e:
                errors.append(str(e))
        lib = Library(db)
        for r in t.rules:
            if not r.активно:
                continue
            row = {"id": r.id, "наименование": r.наименование, "выражение": r.выражение,
                   "сообщение": r.сообщение, "рекомендация": r.рекомендация}
            try:
                expr, refs = self.compile(db, root, t.slots, r.выражение, lib)
                codes = sorted({code for code, _ in refs.values()} - {"изделие"})
                row["компоненты"] = [{"место": code, "изделие": chosen[code].наименование,
                                       "изделие_id": chosen[code].id} for code in codes if code in chosen]
                absent = [code for code in codes if code not in chosen]
                required = {s.код for s in t.slots if s.обязательное}
                if absent:
                    row["статус"] = "ОЖИДАНИЕ" if required.intersection(absent) else "ПРОПУЩЕНО"
                else:
                    args = {alias: contexts[code].get(str(pid)) for alias, (code, pid) in refs.items()}
                    row["значения"] = {}
                    for alias, (code, pid) in refs.items():
                        parameter = db.get(Parameter, pid)
                        value = args[alias]
                        if parameter.тип_параметра == "ENUM" and value is not None:
                            value = db.get(EnumValue, value).value
                        row["значения"][f"{code}.{parameter.обозначение}"] = value
                    ok = expr.interpret({"values": args, "db": db, "svc": config_service})
                    row["статус"] = "ВЫПОЛНЕНО" if ok is True else "НАРУШЕНО"
            except (ConfigError, ValueError, TypeError, ArithmeticError, RecursionError) as e:
                row.update(статус="ОШИБКА", сообщение=str(e))
            checks.append(row)
        # Ограничения самого типового изделия из ПР7 также сохраняют силу.
        for rule in db.query(ProductConstraint).filter_by(изделие_id=root.id, активно=True):
            try:
                expression = config_service.load_call(db, rule.вызов_id, lib)
                ok = expression.interpret({"values": {int(k): v for k, v in values.items()},
                                           "db": db, "svc": config_service})
                checks.append({"наименование": rule.наименование, "статус": "ВЫПОЛНЕНО" if ok else "НАРУШЕНО",
                               "сообщение": rule.сообщение or rule.наименование})
            except (ConfigError, ValueError, TypeError, ArithmeticError, RecursionError) as e:
                checks.append({"наименование": rule.наименование, "статус": "ОШИБКА", "сообщение": str(e)})
        bad = errors or any(c["статус"] in ("НАРУШЕНО", "ОШИБКА") for c in checks)
        ready = not bad and not pending
        return {"допустимо": not bool(bad) and (partial or ready), "готово": ready,
                "ошибки": errors, "проверки": checks, "значения": values,
                "выбор": {s: p.id for s, p in chosen.items()}}

    def specification(self, db, template_id, choices, supplied=None, quantity=1):
        quantity = finite_number(quantity, "Количество сборок", positive=True)
        result = self.check(db, template_id, choices, supplied)
        if not result["готово"]:
            return {**result, "дерево": None, "ведомость": []}
        t = self.template(db, template_id)
        root = db.get(Product, t.изделие_id)
        units = {u.id: u.обозначение for u in db.query(UnitOfMeasure)}
        totals = defaultdict(float)

        def walk(pid, count, path, unit_id=None, code=None):
            if pid in path or len(path) >= 60:
                raise ConfigError("Цикл или превышение глубины спецификации")
            product = db.get(Product, pid)
            unit_id = unit_id or product.ед_изм_id
            node = {"изделие_id": pid, "наименование": product.наименование,
                    "количество": count, "ед_изм": units.get(unit_id), "место": code, "children": []}
            positions = db.execute(text("SELECT * FROM bom_effective(:p)"), {"p": pid}).mappings().all()
            for pos in positions:
                if pos["расход"] == 0:
                    continue
                child_count = finite_number(count * pos["расход"] / pos["для_количества"], "Норма расхода", True)
                node["children"].append(walk(pos["компонент_id"], child_count, path + [pid], pos["ед_изм_id"]))
            if not node["children"]:
                totals[(pid, unit_id)] += count
            return node

        tree = {"изделие_id": root.id, "наименование": root.наименование, "количество": quantity,
                "children": []}
        price = root.цена or 0
        if root.формула_цены_id:
            price = config_service.load_call(db, root.формула_цены_id).interpret(
                {"values": {int(k): v for k, v in result["значения"].items()}, "db": db, "svc": config_service})
        for s in t.slots:
            pid = result["выбор"].get(s.код)
            if pid is None:
                continue
            tree["children"].append(walk(pid, s.количество * quantity, [root.id], code=s.код))
            price += (db.get(Product, pid).цена or 0) * s.количество
        summary = [{"изделие_id": pid, "наименование": db.get(Product, pid).наименование,
                    "ед_изм": units.get(unit), "норма_на_единицу": total / quantity,
                    "количество": total} for (pid, unit), total in sorted(totals.items(), key=lambda i: str(i[0]))]
        if price < 0:
            raise ConfigError("Цена сборки не может быть отрицательной")
        return {**result, "дерево": tree, "ведомость": summary, "количество": quantity,
                "цена": finite_number(price, "Цена сборки"), "стоимость": price * quantity}

    def create(self, db, template_id, choices, supplied, name=None, order_id=None, quantity=1):
        """Повторная проверка перед записью; никакие commit из ПР7 здесь не вызываются."""
        quantity = finite_number(quantity, "Количество сборок", positive=True)
        order = None
        if order_id is not None:
            order = db.query(Order).filter_by(id=order_id).with_for_update().first()
            if not order or order.статус != "ЧЕРНОВИК":
                raise ConfigError("Выберите существующий заказ в статусе ЧЕРНОВИК")
        report = self.specification(db, template_id, choices, supplied, quantity)
        if not report["готово"]:
            raise ConfigError("Сборка недопустима: " + "; ".join(report["ошибки"] +
                              [c.get("сообщение", c["наименование"]) for c in report["проверки"]
                               if c["статус"] not in ("ВЫПОЛНЕНО", "ПРОПУЩЕНО")]))
        t = self.template(db, template_id)
        root = db.get(Product, t.изделие_id)
        variant = Product(класс_id=root.класс_id, наименование=name or root.наименование + " — сборка",
                          артикул="ASM-" + uuid4().hex[:16], вид_конфигурации="ВАРИАНТ",
                          шаблон_id=root.id, тип_изделия="УЗЕЛ",
                          ед_изм_id=root.ед_изм_id, цена=report["цена"])
        db.add(variant)
        db.flush()
        params = effective_parameters(db, root.класс_id)
        for key, value in report["значения"].items():
            pc = params[int(key)]
            field = {"ENUM": "значение_перечисление_id", "STRING": "значение_строка"}.get(
                pc.parameter.тип_параметра, "значение_число")
            db.add(ParameterValue(изделие_id=variant.id, параметр_класса_id=pc.id, **{field: value}))
        counts = defaultdict(float)
        for s in t.slots:
            if s.код in report["выбор"]:
                counts[report["выбор"][s.код]] += s.количество
        for i, (pid, count) in enumerate(counts.items(), 1):
            db.add(BOMItem(изделие_id=variant.id, компонент_id=pid, расход=count, для_количества=1,
                           ед_изм_id=db.get(Product, pid).ед_изм_id, флаг_базы=True,
                           вид_позиции="БАЗА", порядковый_номер=i))
        snapshot = {**report, "описание_параметров": self.parameters(db, root.класс_id)}
        db.add(AssemblyConfiguration(шаблон_id=t.id, изделие_id=variant.id, снимок=snapshot))
        item = None
        if order:
            db.flush()
            item_id = db.execute(text("SELECT assembly_add_to_order(:o, :p, :q)"),
                                 {"o": order.id, "p": variant.id, "q": quantity}).scalar_one()
            item = db.get(OrderItem, item_id)
        db.flush()
        result = {"success": True, "изделие_id": variant.id, "позиция_заказа_id": item.id if item else None,
                  "спецификация": report}
        db.commit()
        return result


assembly_service = AssemblyService()
