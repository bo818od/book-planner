"""FastAPI entry point for BOOK:plan."""

from fastapi import FastAPI

from .api import logs, plans, reading
from reading_events import events
from reading_logging import logging_agent

app = FastAPI(title="BOOK:plan")
events.subscribe(logging_agent.on_event)
app.include_router(reading.router)
app.include_router(logs.router)
app.include_router(plans.router)
