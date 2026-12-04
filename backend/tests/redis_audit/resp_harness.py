from __future__ import annotations

import asyncio
import fnmatch
import time


class LocalAuditRESPServer:
    """Minimal local TCP RESP2 server on 127.0.0.1 for protocol-level audit checks."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self.port = port
        self.store: dict[str, tuple[str, float | None]] = {}
        self.command_log: list[list[str]] = []
        self.server: asyncio.AbstractServer | None = None
        self.frozen: bool = False
        self._writers: set[asyncio.StreamWriter] = set()

    def _prune_if_expired(self, key: str) -> None:
        item = self.store.get(key)
        if item is not None:
            _, exp = item
            if exp is not None and time.time() >= exp:
                self.store.pop(key, None)

    async def _read_command(self, reader: asyncio.StreamReader) -> list[str] | None:
        line = await reader.readline()
        if not line:
            return None
        if line.startswith(b"*"):
            count = int(line[1:].strip())
            parts: list[str] = []
            for _ in range(count):
                hdr = await reader.readline()
                if not hdr.startswith(b"$"):
                    return None
                length = int(hdr[1:].strip())
                data = await reader.readexactly(length)
                await reader.readexactly(2)
                parts.append(data.decode("utf-8"))
            return parts
        return line.decode("utf-8").strip().split()

    @staticmethod
    def _encode_bulk(value: str | None) -> bytes:
        if value is None:
            return b"$-1\r\n"
        raw = value.encode("utf-8")
        return f"${len(raw)}\r\n".encode("ascii") + raw + b"\r\n"

    @staticmethod
    def _encode_array(items: list[bytes]) -> bytes:
        out = [f"*{len(items)}\r\n".encode("ascii")]
        out.extend(items)
        return b"".join(out)

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._writers.add(writer)
        try:
            while True:
                args = await self._read_command(reader)
                if not args:
                    break
                while self.frozen:
                    await asyncio.sleep(0.05)

                cmd = args[0].upper()
                self.command_log.append(args)

                if cmd == "PING":
                    writer.write(
                        b"+PONG\r\n" if len(args) == 1 else self._encode_bulk(args[1])
                    )
                elif cmd in ("CLIENT", "SELECT"):
                    writer.write(b"+OK\r\n")
                elif cmd == "HELLO":
                    writer.write(b"-ERR unknown command\r\n")
                elif cmd == "QUIT":
                    writer.write(b"+OK\r\n")
                    await writer.drain()
                    break
                elif cmd == "GET":
                    key = args[1]
                    self._prune_if_expired(key)
                    item = self.store.get(key)
                    writer.write(self._encode_bulk(item[0] if item else None))
                elif cmd == "SET":
                    key, val = args[1], args[2]
                    exp: float | None = None
                    i = 3
                    while i < len(args):
                        opt = args[i].upper()
                        if opt == "EX" and i + 1 < len(args):
                            exp = time.time() + int(args[i + 1])
                            i += 2
                        elif opt == "PX" and i + 1 < len(args):
                            exp = time.time() + int(args[i + 1]) / 1000.0
                            i += 2
                        else:
                            i += 1
                    self.store[key] = (val, exp)
                    writer.write(b"+OK\r\n")
                elif cmd in ("INCR", "INCRBY"):
                    key = args[1]
                    delta = int(args[2]) if cmd == "INCRBY" and len(args) > 2 else 1
                    self._prune_if_expired(key)
                    cur = int(self.store[key][0]) if key in self.store else 0
                    nxt = cur + delta
                    exp = self.store[key][1] if key in self.store else None
                    self.store[key] = (str(nxt), exp)
                    writer.write(f":{nxt}\r\n".encode("ascii"))
                elif cmd == "EXPIRE":
                    key = args[1]
                    ttl_sec = int(args[2])
                    self._prune_if_expired(key)
                    if key in self.store:
                        self.store[key] = (self.store[key][0], time.time() + ttl_sec)
                        writer.write(b":1\r\n")
                    else:
                        writer.write(b":0\r\n")
                elif cmd == "DEL":
                    deleted = 0
                    for key in args[1:]:
                        if key in self.store:
                            del self.store[key]
                            deleted += 1
                    writer.write(f":{deleted}\r\n".encode("ascii"))
                elif cmd == "SCAN":
                    pattern = "*"
                    i = 2
                    while i < len(args):
                        if args[i].upper() == "MATCH" and i + 1 < len(args):
                            pattern = args[i + 1]
                            i += 2
                        elif args[i].upper() == "COUNT" and i + 1 < len(args):
                            i += 2
                        else:
                            i += 1
                    for k in list(self.store.keys()):
                        self._prune_if_expired(k)
                    matched = [
                        self._encode_bulk(k)
                        for k in self.store
                        if fnmatch.fnmatchcase(k, pattern)
                    ]
                    writer.write(
                        self._encode_array(
                            [self._encode_bulk("0"), self._encode_array(matched)]
                        )
                    )
                elif cmd == "TTL":
                    key = args[1]
                    self._prune_if_expired(key)
                    if key not in self.store:
                        writer.write(b":-2\r\n")
                    elif self.store[key][1] is None:
                        writer.write(b":-1\r\n")
                    else:
                        ttl = max(0, int(round(self.store[key][1] - time.time())))
                        writer.write(f":{ttl}\r\n".encode("ascii"))
                else:
                    writer.write(
                        f"-ERR unsupported command '{cmd}'\r\n".encode("utf-8")
                    )
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionResetError, OSError):
            pass
        finally:
            self._writers.discard(writer)
            try:
                writer.close()
            except Exception:
                pass

    async def start(self) -> int:
        self.server = await asyncio.start_server(
            self._handle_client, self.host, self.port
        )
        self.port = int(self.server.sockets[0].getsockname()[1])
        return self.port

    async def stop(self) -> None:
        for writer in list(self._writers):
            try:
                writer.close()
            except Exception:
                pass
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()
            self.server = None
