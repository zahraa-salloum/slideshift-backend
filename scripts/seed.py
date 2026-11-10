"""Fill a development database with the demo lecturer, courses and projects from the Figma
design, so every screen has realistic data.

    uv run python -m scripts.seed

The demo password comes from SLIDESHIFT_DEMO_PASSWORD, or a random one is generated and
printed once. Refuses to run in production.
"""

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import create_engine, create_session_factory
from app.models import Course, Project, ProjectMode, ProjectStatus, UsageEvent, UsageKind, User
from app.schemas.course import CourseDefaults

DEMO_EMAIL = "demo@example.com"  # example.com is reserved for documentation

COURSES = [
    ("CMPS 200", "Introduction to Programming", ["#8b1a3a", "#d4a055", "#1f1f1f", "#ffffff"]),
    ("CMPS 211", "Discrete Structures", ["#0b6e85", "#48b7ce", "#1f1f1f", "#ffffff"]),
    ("CMPS 256", "Advanced Programming", ["#2e6b3f", "#8bc34a", "#1f1f1f", "#ffffff"]),
]

# (title, course index, mode, status, review, failed, hours ago)
PROJECTS = [
    ("Introduction to Algorithms", 0, ProjectMode.LESSON, ProjectStatus.NEEDS_REVIEW, 2, 0, 2),
    ("Sorting Algorithms", 0, ProjectMode.SLIDES, ProjectStatus.READY, 0, 0, 20),
    ("Graph Traversal", 1, ProjectMode.LESSON, ProjectStatus.PROCESSING, 0, 0, 0.1),
    ("Hash Tables", 1, ProjectMode.SLIDES, ProjectStatus.FAILED, 0, 2, 72),
    ("Recursion", 0, ProjectMode.LESSON, ProjectStatus.READY, 0, 0, 96),
    ("Logic and Proofs", 1, ProjectMode.SLIDES, ProjectStatus.READY, 0, 0, 170),
    ("Object Oriented Design", 2, ProjectMode.LESSON, ProjectStatus.NEEDS_REVIEW, 1, 0, 180),
    ("Big O Notation", 0, ProjectMode.SLIDES, ProjectStatus.READY, 0, 0, 340),
    ("Sets and Relations", 1, ProjectMode.LESSON, ProjectStatus.READY, 0, 0, 350),
    ("Exceptions", 2, ProjectMode.SLIDES, ProjectStatus.FAILED, 0, 1, 500),
    ("Linked Lists", 0, ProjectMode.LESSON, ProjectStatus.READY, 0, 0, 700),
    ("Generics", 2, ProjectMode.SLIDES, ProjectStatus.NEEDS_REVIEW, 1, 0, 720),
]


async def main() -> None:
    settings = get_settings()
    if settings.is_production:
        raise SystemExit("Refusing to seed a production database.")
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    configured = settings.demo_password.get_secret_value() if settings.demo_password else None
    password = configured or secrets.token_urlsafe(9) + "7"
    async with factory() as db:
        if (await db.execute(select(User).where(User.email == DEMO_EMAIL))).scalar_one_or_none():
            print(f"{DEMO_EMAIL} already exists. Nothing to do.")  # noqa: T201
            await engine.dispose()
            return
        user = User(
            email=DEMO_EMAIL, full_name="Demo Lecturer", password_hash=hash_password(password)
        )
        db.add(user)
        await db.flush()
        courses = []
        for code, name, colors in COURSES:
            course = Course(
                owner_id=user.id,
                code=code,
                name=name,
                term="Fall 2026",
                colors=colors,
                defaults=CourseDefaults().model_dump(),
            )
            db.add(course)
            courses.append(course)
        await db.flush()
        now = datetime.now(UTC)
        for title, idx, mode, status, review, failed, hours in PROJECTS:
            stamp = now - timedelta(hours=hours)
            db.add(
                Project(
                    owner_id=user.id,
                    course_id=courses[idx].id,
                    title=title,
                    mode=mode,
                    status=status,
                    slide_count=20,
                    review_count=review,
                    failed_count=failed,
                    created_at=stamp,
                    updated_at=stamp,
                )
            )
        db.add(
            UsageEvent(user_id=user.id, kind=UsageKind.RUN, model="seed", cost_usd=Decimal("7.40"))
        )
        await db.commit()
    await engine.dispose()
    if configured:
        print(f"Seeded {DEMO_EMAIL}. The password is SLIDESHIFT_DEMO_PASSWORD in .env.")  # noqa: T201
    else:
        print(f"Seeded {DEMO_EMAIL} with password: {password}")  # noqa: T201


if __name__ == "__main__":
    asyncio.run(main())
