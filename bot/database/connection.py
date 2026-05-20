from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3

import aiosqlite

from bot.app_paths import ROOT_DIR


class Database:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._connection: aiosqlite.Connection | None = None
        self._operation_lock = asyncio.Lock()
        self._retry_attempts = 5
        self._retry_delay_seconds = 0.2

    async def connect(self) -> None:
        db_path = self._resolve_sqlite_path(self.database_url)
        db_path.parent.mkdir(parents=True, exist_ok=True)

        self._connection = await aiosqlite.connect(db_path, timeout=30)
        self._connection.row_factory = aiosqlite.Row
        await self._connection.execute("PRAGMA busy_timeout = 30000")
        await self._connection.execute("PRAGMA journal_mode = WAL")
        await self._connection.execute("PRAGMA synchronous = NORMAL")
        await self._connection.execute("PRAGMA foreign_keys = ON")
        await self._connection.commit()

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
            self._connection = None

    @property
    def connection(self) -> aiosqlite.Connection:
        if self._connection is None:
            raise RuntimeError("Database connection is not initialized.")
        return self._connection

    async def execute(self, query: str, parameters: tuple = ()) -> None:
        async with self._operation_lock:
            await self._run_with_retry(self._execute_and_commit, query, parameters)

    async def fetchone(self, query: str, parameters: tuple = ()) -> aiosqlite.Row | None:
        async with self._operation_lock:
            return await self._run_with_retry(self._fetchone, query, parameters)

    async def fetchall(self, query: str, parameters: tuple = ()) -> list[aiosqlite.Row]:
        async with self._operation_lock:
            return await self._run_with_retry(self._fetchall, query, parameters)

    async def _execute_and_commit(self, query: str, parameters: tuple) -> None:
        await self.connection.execute(query, parameters)
        await self.connection.commit()

    async def _fetchone(self, query: str, parameters: tuple) -> aiosqlite.Row | None:
        async with self.connection.execute(query, parameters) as cursor:
            return await cursor.fetchone()

    async def _fetchall(self, query: str, parameters: tuple) -> list[aiosqlite.Row]:
        async with self.connection.execute(query, parameters) as cursor:
            return await cursor.fetchall()

    async def _run_with_retry(self, operation, query: str, parameters: tuple):
        for attempt in range(1, self._retry_attempts + 1):
            try:
                return await operation(query, parameters)
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() or attempt == self._retry_attempts:
                    raise
                await asyncio.sleep(self._retry_delay_seconds * attempt)

    @staticmethod
    def _resolve_sqlite_path(database_url: str) -> Path:
        prefix = "sqlite:///"
        if not database_url.startswith(prefix):
            raise ValueError("Only sqlite:/// URLs are supported in this initial version.")

        relative_path = database_url.removeprefix(prefix)
        db_path = Path(relative_path)
        if not db_path.is_absolute():
            db_path = ROOT_DIR / db_path
        return db_path
