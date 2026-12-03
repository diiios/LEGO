"""Добавить демоданные ПР8 без сброса ПР1–7: python fill_assembly_data.py."""
import asyncio

from main import SessionLocal, startup_event
from assembly_seed import load_assembly_test_data


if __name__ == "__main__":
    asyncio.run(startup_event())
    with SessionLocal() as db:
        load_assembly_test_data(db)
    print("ПР8: шаблон платформы LEGO и библиотека компонентов готовы")
