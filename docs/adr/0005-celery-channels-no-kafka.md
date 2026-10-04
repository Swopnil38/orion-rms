# ADR 0005: Celery + Redis for jobs; Channels + Redis for realtime; no Kafka

**Status:** Accepted · **Date:** 2026-10-04

## Context

ORION needs background jobs (forecasts, notifications, reports) and realtime pushes (KDS, POS, Host). v1.0 used Kafka.

## Decision

Celery with a Redis broker and django-celery-beat; Django Channels with channels-redis for WebSockets. Domain events are in-process (`core.events`), dispatched after commit; durable handlers enqueue idempotent Celery tasks keyed by event ID.

## Consequences

Far less infrastructure. Events are not a replayable log; anything that must survive a crash goes through a Celery task.
