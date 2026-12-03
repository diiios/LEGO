"""Повторяемые демоданные ПР8. Существующие объекты ПР1–7 не удаляются."""
from assembly_models import AssemblyTemplate
from assembly_service import assembly_service
from models import (BOMItem, Classificator, Enumeration, EnumValue, Parameter,
                    ParameterClass, ParameterValue, Product, UnitOfMeasure)


def load_assembly_test_data(db):
    existing = db.query(Product).filter_by(артикул="LAB8-PLATFORM").first()
    if existing and db.query(AssemblyTemplate).filter_by(изделие_id=existing.id).first():
        return

    def node(name, parent=None, terminal=True):
        n = db.query(Classificator).filter_by(название=name, родительский_id=parent).first()
        if not n:
            n = Classificator(название=name, родительский_id=parent,
                              тип_элемента="терминальный" if terminal else "промежуточный")
            db.add(n)
            db.flush()
        return n.id

    root = node("Конструктор LEGO (ПР8)", terminal=False)
    platform = node("Платформы LEGO по заказу", root)
    components = node("Компоненты LEGO Technic (ПР8)", root, False)
    chassis = node("Шасси LEGO (ПР8)", components)
    wheels = node("Колёса LEGO (ПР8)", components)
    bodies = node("Кузова LEGO (ПР8)", components)
    material_class = node("Материалы LEGO (ПР8)", root)
    pcs = db.query(UnitOfMeasure).filter_by(обозначение="шт").first()
    if not pcs:
        pcs = UnitOfMeasure(код="796", наименование="Штука", обозначение="шт")
        db.add(pcs)
        db.flush()
    enum = db.query(Enumeration).filter_by(name="Материал LEGO (ПР8)").first()
    if not enum:
        enum = Enumeration(name="Материал LEGO (ПР8)")
        db.add(enum)
        db.flush()
    materials = {}
    for i, label in enumerate(["ABS", "Поликарбонат", "Резина", "Металл"], 1):
        ev = db.query(EnumValue).filter_by(enumeration_id=enum.id, value=label).first()
        if not ev:
            ev = EnumValue(enumeration_id=enum.id, value=label, sort_order=i)
            db.add(ev)
            db.flush()
        materials[label] = ev.id
    params = {}
    for symbol, label, typ, unit in [("п8_масса", "Масса / предельная масса сборки", "REAL", "г"),
                                     ("п8_нагрузка", "Допустимая / требуемая нагрузка", "REAL", "г"),
                                     ("п8_диаметр", "Диаметр соединения", "REAL", "мм"),
                                     ("п8_материал", "Материал компонента", "ENUM", None),
                                     ("п8_цвет", "Цвет компонента", "STRING", None)]:
        p = db.query(Parameter).filter_by(обозначение=symbol).first()
        if not p:
            p = Parameter(обозначение=symbol, полное_имя=label, тип_параметра=typ,
                          единица_измерения=unit, перечисление_id=enum.id if typ == "ENUM" else None)
            db.add(p)
            db.flush()
        params[symbol] = p

    def link(cid, symbol, minimum=None, maximum=None, default=None, group="Характеристики"):
        pc = db.query(ParameterClass).filter_by(класс_id=cid, параметр_id=params[symbol].id).first()
        if not pc:
            pc = ParameterClass(класс_id=cid, параметр_id=params[symbol].id,
                                мин_значение=minimum, макс_значение=maximum, обязательный=1,
                                значение_по_умолчанию=default, флаг_конфигурации=cid == platform, группа=group)
            db.add(pc)
            db.flush()
        return pc

    links = {}
    for symbol, mn, mx, default, group in [("п8_масса", 1, 500, "150", "Нагрузочные характеристики"),
                                           ("п8_нагрузка", 1, 10000, "1000", "Нагрузочные характеристики")]:
        links[(platform, symbol)] = link(platform, symbol, mn, mx, default, group)
    for symbol, mn, mx, group in [("п8_масса", 0.1, 500, "Нагрузочные характеристики"),
                                 ("п8_нагрузка", 1, 10000, "Нагрузочные характеристики"),
                                 ("п8_диаметр", 1, 20, "Геометрические размеры"),
                                 ("п8_материал", None, None, "Материалы"),
                                 ("п8_цвет", None, None, "Внешний вид")]:
        links[(components, symbol)] = link(components, symbol, mn, mx, group=group)
    links[(chassis, "п8_масса")] = link(chassis, "п8_масса", 1, 80, group="Нагрузочные характеристики")

    def product(sku, name, cid, price, values=None, template=False):
        p = db.query(Product).filter_by(артикул=sku).first()
        if not p:
            p = Product(артикул=sku, наименование=name, класс_id=cid, цена=price, ед_изм_id=pcs.id,
                        тип_изделия="УЗЕЛ" if template else "ДЕТАЛЬ",
                        вид_конфигурации="ТИПОВОЕ" if template else "ПРОСТОЕ")
            db.add(p)
            db.flush()
            for symbol, value in (values or {}).items():
                pc = links.get((cid, symbol)) or links[(components, symbol)]
                field = {"ENUM": "значение_перечисление_id", "STRING": "значение_строка"}.get(
                    params[symbol].тип_параметра, "значение_число")
                db.add(ParameterValue(изделие_id=p.id, параметр_класса_id=pc.id, **{field: value}))
        return p

    base = product("LAB8-PLATFORM", "Платформа LEGO Technic на заказ", platform, 100, template=True)
    good_chassis = product("LAB8-CHASSIS", "Шасси 4.8 мм, синее", chassis, 150,
                           dict(п8_масса=40, п8_нагрузка=2000, п8_диаметр=4.8,
                                п8_материал=materials["ABS"], п8_цвет="Синий"))
    good_wheel = product("LAB8-WHEEL", "Колесо 4.8 мм", wheels, 25,
                         dict(п8_масса=12, п8_нагрузка=1500, п8_диаметр=4.8,
                              п8_материал=materials["Резина"], п8_цвет="Чёрный"))
    product("LAB8-WHEEL-BAD", "Тяжёлое колесо 6 мм (конфликт)", wheels, 30,
            dict(п8_масса=50, п8_нагрузка=500, п8_диаметр=6,
                 п8_материал=materials["Резина"], п8_цвет="Чёрный"))
    product("LAB8-CHASSIS-METAL", "Металлическое шасси (конфликт материала)", chassis, 200,
            dict(п8_масса=60, п8_нагрузка=2000, п8_диаметр=4.8,
                 п8_материал=materials["Металл"], п8_цвет="Синий"))
    product("LAB8-BODY", "Кузов синий", bodies, 60,
            dict(п8_масса=20, п8_нагрузка=1000, п8_диаметр=4.8,
                 п8_материал=materials["ABS"], п8_цвет="Синий"))
    product("LAB8-BODY-RED", "Кузов красный (конфликт цвета)", bodies, 60,
            dict(п8_масса=20, п8_нагрузка=1000, п8_диаметр=4.8,
                 п8_материал=materials["ABS"], п8_цвет="Красный"))
    hub = product("LAB8-HUB", "Ступица колеса LEGO", material_class, 10)
    tire = product("LAB8-TIRE", "Покрышка LEGO", material_class, 15)
    for child in (hub, tire):
        if not db.query(BOMItem).filter_by(изделие_id=good_wheel.id, компонент_id=child.id).first():
            db.add(BOMItem(изделие_id=good_wheel.id, компонент_id=child.id, расход=1,
                           для_количества=1, ед_изм_id=pcs.id, флаг_базы=True, вид_позиции="БАЗА"))
    db.commit()
    slots = [dict(код="шасси", наименование="Шасси", класс_id=chassis, обязательное=True,
                  количество=1, по_умолчанию_id=good_chassis.id),
             dict(код="колеса", наименование="Колёса", класс_id=wheels, обязательное=True,
                  количество=4, по_умолчанию_id=good_wheel.id),
             dict(код="кузов", наименование="Кузов (опция)", класс_id=bodies, обязательное=False,
                  количество=1, по_умолчанию_id=None)]
    definitions = [
        ("Соединение колёс и шасси", "шасси.п8_диаметр = колеса.п8_диаметр", "Не совпадают диаметры соединений", "Выберите колёса с диаметром соединения шасси"),
        ("Нагрузка шасси", "шасси.п8_нагрузка >= изделие.п8_нагрузка", "Шасси не выдерживает требуемую нагрузку", "Снизьте нагрузку или выберите другое шасси"),
        ("Нагрузка колеса", "колеса.п8_нагрузка >= изделие.п8_нагрузка", "Недостаточная нагрузочная способность колеса", "Выберите усиленные колёса"),
        ("Масса ходовой части", "шасси.п8_масса + 4 * колеса.п8_масса <= изделие.п8_масса", "Превышена предельная масса ходовой части", "Выберите более лёгкие компоненты"),
        ("Материал шасси", 'шасси.п8_материал IN ("ABS", "Поликарбонат")', "Материал шасси не разрешён шаблоном", "Выберите пластиковое шасси"),
        ("Цвет кузова", "кузов.п8_цвет = шасси.п8_цвет", "Цвет кузова не совпадает с цветом шасси", "Выберите кузов того же цвета"),
        ("Масса с кузовом", "шасси.п8_масса + 4 * колеса.п8_масса + кузов.п8_масса <= изделие.п8_масса", "Превышена масса сборки с кузовом", "Уберите кузов или выберите более лёгкую ходовую часть"),
    ]
    assembly_service.save_template(db, dict(изделие_id=base.id,
        описание="Выберите совместимые шасси, четыре колеса и необязательный кузов. Значения учебные.",
        места=slots, правила=[dict(наименование=n, выражение=e, сообщение=m, рекомендация=r, активно=True)
                             for n, e, m, r in definitions]))
