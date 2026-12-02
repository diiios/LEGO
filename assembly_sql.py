"""ПР8: совместимая миграция и атомарное добавление проверенной сборки в заказ."""

MIGRATION_SQL = '''
ALTER TABLE "параметр_класса" ADD COLUMN IF NOT EXISTS "группа" VARCHAR(100);
'''

FUNCTIONS_SQL = r'''
CREATE OR REPLACE FUNCTION assembly_add_to_order(pOrder integer, pProduct integer, pQuantity double precision)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE vStatus varchar; vId integer; vPrice double precision;
BEGIN
    SELECT "статус" INTO vStatus FROM "заказ" WHERE id = pOrder FOR UPDATE;
    IF vStatus IS DISTINCT FROM 'ЧЕРНОВИК' THEN
        RAISE EXCEPTION 'Заказ не найден или уже согласован';
    END IF;
    IF pQuantity IS NULL OR pQuantity <= 0 OR pQuantity >= 'Infinity'::float8 OR pQuantity = 'NaN'::float8 THEN
        RAISE EXCEPTION 'Количество должно быть положительным конечным числом';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM "конфигурация_сборки" c WHERE c."изделие_id" = pProduct
                   AND (c."снимок" ->> 'готово')::boolean IS TRUE) THEN
        RAISE EXCEPTION 'Отсутствует проверенная конфигурация сборки';
    END IF;
    SELECT "цена" INTO vPrice FROM "изделие" WHERE id = pProduct;
    INSERT INTO "позиция_заказа" ("заказ_id", "номер", "изделие_id", "количество", "цена")
    SELECT pOrder, COALESCE(MAX("номер"), 0) + 1, pProduct, pQuantity, COALESCE(vPrice, 0)
    FROM "позиция_заказа" WHERE "заказ_id" = pOrder RETURNING id INTO vId;
    RETURN vId;
END $$;
'''
