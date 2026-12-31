"""One persistent TCP connection, read-back, push feedback and reconnect."""
import asyncio
from collections.abc import Callable
import logging
from contextlib import suppress

from .protocol import Address, Decoder, get_message, set_message

_LOGGER = logging.getLogger(__name__)


class SQError(Exception):
    """Connection or command failed."""


async def close_writer(writer):
    writer.close()
    with suppress(OSError, TimeoutError):
        await asyncio.wait_for(writer.wait_closed(), 1)


async def probe(host: str, port: int, channel: int) -> None:
    """Read Input 1 mute; no mixer settings changed."""
    address = (0, 0)
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 4)
    try:
        decoder = Decoder(channel)
        writer.write(get_message(channel, address))
        await asyncio.wait_for(writer.drain(), 2)
        async with asyncio.timeout(3):
            while chunk := await reader.read(1024):
                if any(a == address and value in (0, 1) for a, value in decoder.feed(chunk)):
                    return
            raise SQError("Mixer closed the connection")
    finally:
        await close_writer(writer)


class SQClient:
    def __init__(self, host: str, port: int, channel: int, parameters: dict[Address, str], poll_interval: float = 5, query_timeout: float = 1.0):
        self.host, self.port, self.channel = host, port, channel
        self.parameters = parameters
        self.poll_interval = poll_interval
        self.query_timeout = query_timeout
        self.values: dict[Address, int] = {}
        self.writer = None
        self.connected = False
        self.lock = asyncio.Lock()
        self.pending: tuple[Address, asyncio.Future] | None = None
        self.listeners: dict[Address, set[Callable]] = {}

    def subscribe(self, address: Address, callback: Callable):
        listeners = self.listeners.setdefault(address, set())
        listeners.add(callback)
        def remove():
            listeners.discard(callback)
        return remove

    def _notify(self, address):
        for callback in list(self.listeners.get(address, ())):
            try:
                callback()
            except Exception:
                _LOGGER.exception("SQ listener error")

    def _update(self, address, value):
        if self.values.get(address) != value:
            self.values[address] = value
            self._notify(address)

    def _forget(self, address):
        if address in self.values:
            self.values.pop(address)
            self._notify(address)

    def _disconnect(self):
        self.connected = False
        if self.pending and not self.pending[1].done():
            self.pending[1].cancel()
        for address in list(self.values):
            self._forget(address)

    async def _reader(self, reader):
        decoder = Decoder(self.channel)
        try:
            while chunk := await reader.read(4096):
                for address, raw in decoder.feed(chunk):
                    kind = self.parameters.get(address)
                    if kind is None or (kind == "mute" and raw not in (0, 1)):
                        continue
                    self._update(address, raw)
                    if self.pending and self.pending[0] == address and not self.pending[1].done():
                        self.pending[1].set_result(raw)
            raise SQError("Mixer disconnected")
        finally:
            self._disconnect()

    async def _exchange(self, address, set_raw=None):
        """One request at a time; update from actual response only."""
        async with self.lock:
            if not self.connected or self.writer is None or self.writer.is_closing():
                raise SQError("Mixer not connected")
            if set_raw is not None and address not in self.values:
                raise SQError("Parameter not yet confirmed by mixer")
            writer = self.writer
            future = None
            try:
                if set_raw is not None:
                    writer.write(set_message(self.channel, address, set_raw))
                    await asyncio.wait_for(writer.drain(), 2)
                    # Allow the SQ to process the write and any unsolicited echo
                    # before explicitly reading back the parameter.
                    await asyncio.sleep(0.03)
                    if not self.connected or self.writer is not writer:
                        raise SQError("Mixer disconnected")
                future = asyncio.get_running_loop().create_future()
                self.pending = (address, future)
                writer.write(get_message(self.channel, address))
                await asyncio.wait_for(writer.drain(), 2)
                return await asyncio.wait_for(asyncio.shield(future), self.query_timeout)
            except TimeoutError:
                self._forget(address)
                raise SQError("No reply for parameter %02X/%02X" % address) from None
            except OSError as exc:
                writer.close()
                raise SQError("Connection lost") from exc
            except asyncio.CancelledError:
                if not self.connected and not asyncio.current_task().cancelling():
                    raise SQError("Mixer disconnected") from None
                raise
            finally:
                self.pending = None
                if future is not None and not future.done():
                    future.cancel()

    async def set_value(self, address: Address, value: int):
        kind = self.parameters.get(address)
        if kind is None or (kind == "mute" and value not in (0, 1)):
            raise SQError("Invalid parameter")
        result = await self._exchange(address, value)
        if kind == "mute" and result != value:
            raise SQError("Mixer did not confirm the requested mute state")
        if kind == "level" and abs(result - value) > 128:
            raise SQError("Mixer returned a different level; check routing and fader law")
        # Minor quantization at the mixer is reflected by raw read-back.

    async def _poll(self):
        while self.connected:
            success = 0
            for address in self.parameters:
                try:
                    await self._exchange(address)
                    success += 1
                except SQError as exc:
                    _LOGGER.debug("%s", exc)
                    if not self.connected:
                        return
                await asyncio.sleep(0.02)
            if not success:
                raise SQError("No SQ parameters replied")
            await asyncio.sleep(self.poll_interval)

    async def run(self):
        """Called as HA background task; cancellation closes everything."""
        delay = 1
        while True:
            tasks = []
            writer = None
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), 4)
                self.writer = writer
                self.connected = True
                tasks = [asyncio.create_task(self._reader(reader)), asyncio.create_task(self._poll())]
                delay = 1
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            except (OSError, TimeoutError, SQError) as exc:
                _LOGGER.debug("SQ connection %s:%s: %s", self.host, self.port, exc)
            finally:
                self._disconnect()
                self.writer = None
                for task in tasks:
                    task.cancel()
                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
                if writer is not None:
                    await close_writer(writer)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)
