"""ПР8 (усложнённая): шаблон сборки, места компонентов и межкомпонентные правила."""
from sqlalchemy import (JSON, Boolean, CheckConstraint, Column, Float, ForeignKey,
                        Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import relationship

from models import Base


class AssemblyTemplate(Base):
    __tablename__ = "шаблон_сборки"

    id = Column(Integer, primary_key=True)
    изделие_id = Column(Integer, ForeignKey("изделие.id", ondelete="RESTRICT"), nullable=False, unique=True)
    описание = Column(Text)
    slots = relationship("AssemblySlot", cascade="all, delete-orphan", order_by="AssemblySlot.id")
    rules = relationship("AssemblyRule", cascade="all, delete-orphan", order_by="AssemblyRule.id")


class AssemblySlot(Base):
    __tablename__ = "место_компонента"

    id = Column(Integer, primary_key=True)
    шаблон_id = Column(Integer, ForeignKey("шаблон_сборки.id", ondelete="CASCADE"), nullable=False)
    код = Column(String(50), nullable=False)
    наименование = Column(String(200), nullable=False)
    класс_id = Column(Integer, ForeignKey("классификатор.id", ondelete="RESTRICT"), nullable=False)
    обязательное = Column(Boolean, nullable=False, default=True)
    количество = Column(Float, nullable=False, default=1)
    по_умолчанию_id = Column(Integer, ForeignKey("изделие.id", ondelete="RESTRICT"))

    __table_args__ = (
        UniqueConstraint("шаблон_id", "код", name="uq_место_компонента"),
        CheckConstraint("количество > 0", name="ck_место_количество"),
    )


class AssemblyRule(Base):
    __tablename__ = "правило_сборки"

    id = Column(Integer, primary_key=True)
    шаблон_id = Column(Integer, ForeignKey("шаблон_сборки.id", ondelete="CASCADE"), nullable=False)
    наименование = Column(String(200), nullable=False)
    выражение = Column(Text, nullable=False)
    сообщение = Column(Text, nullable=False)
    рекомендация = Column(Text)
    активно = Column(Boolean, nullable=False, default=True)


class AssemblyConfiguration(Base):
    """Снимок выбора и параметров; итоговый состав хранится в обычном BOM из ПР5."""
    __tablename__ = "конфигурация_сборки"

    id = Column(Integer, primary_key=True)
    шаблон_id = Column(Integer, ForeignKey("шаблон_сборки.id", ondelete="RESTRICT"), nullable=False)
    изделие_id = Column(Integer, ForeignKey("изделие.id", ondelete="CASCADE"), nullable=False, unique=True)
    снимок = Column(JSON, nullable=False)
