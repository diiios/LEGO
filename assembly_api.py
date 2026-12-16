"""ПР8 (усложнённая): REST API конструктора сборок."""
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from assembly_models import AssemblyConfiguration
from assembly_service import assembly_service as svc
from config_api import handle
from config_service import ConfigError
from models import Product

router = APIRouter(prefix="/assembly", tags=["ПР8. Конструктор сборок"])
_get_db = None


def get_db():
    yield from _get_db()


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SlotIn(Input):
    код: str = Field(min_length=1, max_length=50)
    наименование: str = Field(min_length=1, max_length=200)
    класс_id: int = Field(gt=0)
    обязательное: bool = True
    количество: float = Field(default=1, gt=0)
    по_умолчанию_id: int | None = Field(default=None, gt=0)


class RuleIn(Input):
    наименование: str = Field(min_length=1, max_length=200)
    выражение: str = Field(min_length=1, max_length=4000,
                           description="Например: шасси.диаметр = колеса.диаметр AND колеса.нагрузка >= изделие.нагрузка")
    сообщение: str = Field(min_length=1, max_length=2000)
    рекомендация: str | None = Field(default=None, max_length=2000)
    активно: bool = True


class TemplateIn(Input):
    изделие_id: int = Field(gt=0)
    описание: str | None = None
    места: list[SlotIn] = Field(min_length=1, max_length=100)
    правила: list[RuleIn] = Field(default_factory=list, max_length=100)


class SelectionIn(Input):
    выбор: dict[str, int | None] = Field(default_factory=dict,
                                       description="Код места → ID компонента; null — явно убрать компонент")
    значения: dict[int, Any] = Field(default_factory=dict, description="ID параметра сборки → значение")
    частичная: bool = False
    количество: float = Field(default=1, gt=0)


class CreateIn(SelectionIn):
    наименование: str | None = Field(default=None, min_length=1, max_length=200)
    заказ_id: int | None = Field(default=None, gt=0)


class LibraryIn(Input):
    поиск: str = ""
    параметры: dict[int, Any] = Field(default_factory=dict)


@router.get("/templates", summary="Список шаблонов сборок")
@handle
def templates(db: Session = Depends(get_db)):
    return svc.templates(db)


@router.get("/templates/{template_id}", summary="Места, параметры и правила шаблона")
@handle
def template(template_id: int, db: Session = Depends(get_db)):
    return svc.card(db, template_id)


@router.post("/templates", summary="Создать шаблон сборки")
@handle
def create_template(body: TemplateIn, db: Session = Depends(get_db)):
    return svc.save_template(db, body.model_dump())


@router.put("/templates/{template_id}", summary="Изменить шаблон, места и правила")
@handle
def update_template(template_id: int, body: TemplateIn, db: Session = Depends(get_db)):
    return svc.save_template(db, body.model_dump(), template_id)


@router.delete("/templates/{template_id}", summary="Удалить неиспользуемый шаблон")
@handle
def delete_template(template_id: int, db: Session = Depends(get_db)):
    return svc.delete_template(db, template_id)


@router.get("/templates/{template_id}/components/{code}", summary="Открытая библиотека компонентов места")
@handle
def components(template_id: int, code: str, поиск: str = "", db: Session = Depends(get_db)):
    return svc.library(db, template_id, code, поиск)


@router.post("/templates/{template_id}/components/{code}/search", summary="Отбор компонентов по параметрам")
@handle
def search(template_id: int, code: str, body: LibraryIn, db: Session = Depends(get_db)):
    return svc.library(db, template_id, code, body.поиск, body.параметры)


@router.post("/templates/{template_id}/check", summary="Проверить совместимость без сохранения")
@handle
def check(template_id: int, body: SelectionIn, db: Session = Depends(get_db)):
    return svc.check(db, template_id, body.выбор, body.значения, body.частичная)


@router.post("/templates/{template_id}/specification", summary="Полная BOM и сводная ведомость материалов")
@handle
def specification(template_id: int, body: SelectionIn, db: Session = Depends(get_db)):
    return svc.specification(db, template_id, body.выбор, body.значения, body.количество)


@router.post("/templates/{template_id}/configurations", summary="Сохранить допустимую сборку, при необходимости — в заказ")
@handle
def create(template_id: int, body: CreateIn, db: Session = Depends(get_db)):
    return svc.create(db, template_id, body.выбор, body.значения, body.наименование, body.заказ_id, body.количество)


@router.get("/configurations/{product_id}", summary="Снимок состава и результатов проверки сохранённой сборки")
@handle
def configuration(product_id: int, db: Session = Depends(get_db)):
    c = db.query(AssemblyConfiguration).filter_by(изделие_id=product_id).first()
    if not c:
        raise ConfigError("Конфигурация сборки не найдена")
    product = db.get(Product, c.изделие_id)
    return {"изделие_id": c.изделие_id, "шаблон_id": c.шаблон_id, "снимок": c.снимок,
            "изделие": svc.product_json(product),
            "параметры": c.снимок.get("описание_параметров") or svc.parameters(db, product.класс_id)}
