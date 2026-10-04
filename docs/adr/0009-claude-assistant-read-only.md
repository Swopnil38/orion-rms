# ADR 0009: Claude API for the assistant, read-only tools, drafts only

**Status:** Accepted · **Date:** 2026-10-04

## Context

The ORION Assistant (AI-ASSIST-01, R2) answers managers' questions over their data.

## Decision

The assistant calls the Claude API (`anthropic` SDK, model from `ORION_LLM_MODEL`). Its tools are thin wrappers over tenant-scoped selectors run with the asking user's permissions. Action tools only create draft `Recommendation`s that a human approves in the normal UI. Every conversation and tool call is logged.

## Consequences

The LLM has no write path to the database and cannot see data the user cannot see.
