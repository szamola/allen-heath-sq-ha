"""Standard-library tests emulating an SQ TCP MIDI session."""
import asyncio
import pathlib
import sys
import types
import unittest

# Load the independent protocol/client without importing HA entry setup.
package = types.ModuleType("allen_heath_sq")
package.__path__ = [str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "allen_heath_sq")]
sys.modules["allen_heath_sq"] = package

from allen_heath_sq.protocol import (Decoder, build_strips, db_to_raw, raw_to_db,
                                    get_message, set_message)
from allen_heath_sq.client import SQClient, SQError, probe


class ProtocolTest(unittest.TestCase):
    def test_strip_addresses(self):
        channels = build_strips(list(range(1,7)), [1,2], [1,2])
        self.assertEqual(len(channels), 11)
        expected = [(0, i, 0x40, i) for i in range(6)] + [
            (0,0x44,0x4F,0), (0,0x45,0x4F,1), (0,0x46,0x4F,2),
            (0,0x55,0x4F,0x11), (0,0x56,0x4F,0x12)]
        self.assertEqual([(*s.mute,*s.level) for s in channels], expected)
        self.assertEqual(len(set(a for s in channels for a in (s.mute,s.level))),22)
        with self.assertRaises(ValueError):
            build_strips([1,1], [], [])
        with self.assertRaises(ValueError):
            build_strips([], [13], [])
        self.assertEqual(build_strips([],[],[],False), [])

    def test_regression_from_user(self):
        self.assertEqual(get_message(1,(0x40,0)),bytes.fromhex("B0 63 40 B0 62 00 B0 60 7F"))
        self.assertEqual(set_message(1,(0x40,0),db_to_raw(-10,"linear")),
                         bytes.fromhex("B0 63 40 B0 62 00 B0 06 6D B0 26 39"))
        self.assertAlmostEqual(raw_to_db(0x76*128+1,"linear"), -0.8, places=1)

    def test_wire_and_fader_law(self):
        for law in ("linear","audio"):
            self.assertEqual(db_to_raw(-90,law),0)
            self.assertEqual(raw_to_db(0,law),-90)
            self.assertAlmostEqual(raw_to_db(db_to_raw(-10,law),law),-10,delta=0.1)
            self.assertAlmostEqual(raw_to_db(db_to_raw(0,law),law),0,delta=0.1)
            self.assertEqual(raw_to_db(db_to_raw(10,law),law),10)
            levels = [db_to_raw(x,law) for x in range(-90,11)]
            self.assertEqual(levels,sorted(levels))
        self.assertEqual(db_to_raw(0,"linear"),0x76*128+0x5C)
        self.assertEqual(db_to_raw(0,"audio"),0x62*128)
        self.assertEqual(db_to_raw(-20,"linear"),0x64*128+0x16)
        with self.assertRaises(ValueError):
            db_to_raw(float("nan"),"linear")
        with self.assertRaises(ValueError):
            db_to_raw(11,"linear")

    def test_stream(self):
        decoder = Decoder(1)
        message = bytes.fromhex("B0 63 40 62 00 B1 63 12 B0 06 F8 76 26 01")
        result = []
        for b in message:
            result.extend(decoder.feed(bytes([b])))
        self.assertEqual(result,[((0x40,0),0x76*128+1)])
        self.assertEqual(decoder.feed(bytes.fromhex("F0 01 02 06 03 F7 C0 05 F8")), [])
        self.assertEqual(decoder.feed(set_message(2,(0,0),1)), [])

    def test_two_messages_one_chunk(self):
        d=Decoder(4)
        self.assertEqual(d.feed(set_message(4,(0,1),0)+set_message(4,(0x4F,0),123)), [((0,1),0),((0x4F,0),123)])


class FakeSQ:
    def __init__(self):
        self.values = {(0,0):0,(0x40,0):db_to_raw(-10,"linear"),(0,0x44):1}
        self.writes = []
        self.clients = set()

    async def handle(self, reader, writer):
        self.clients.add(writer)
        address=None
        coarse=None
        msb=None
        try:
            while True:
                status, cc, value = await reader.readexactly(3)
                if status != 0xB0:
                    continue
                if cc==0x63:
                    msb=value
                elif cc==0x62:
                    address=(msb,value)
                elif cc==0x06:
                    coarse=value
                elif cc==0x26:
                    self.values[address]=coarse*128+value
                    self.writes.append((address,self.values[address]))
                elif cc==0x60 and value==0x7F and address in self.values:
                    reply=set_message(1,address,self.values[address])
                    writer.write(reply[:5])
                    await writer.drain()
                    writer.write(reply[5:])
                    await writer.drain()
        except (asyncio.IncompleteReadError, OSError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def push(self,address,value):
        self.values[address]=value
        for writer in self.clients:
            writer.write(set_message(1,address,value))
            await writer.drain()


async def wait_for_condition(predicate, timeout=4):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


class ClientTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mixer=FakeSQ()
        self.server=await asyncio.start_server(self.mixer.handle,"127.0.0.1",0)
        self.port=self.server.sockets[0].getsockname()[1]
        self.task=None

    async def asyncTearDown(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
        for writer in list(self.mixer.clients):
            writer.close()
        self.server.close()
        await self.server.wait_closed()

    async def test_probe_only_read(self):
        await probe("127.0.0.1",self.port,1)
        self.assertEqual(self.mixer.writes,[])

    async def test_initial_state_write_push_reconnect(self):
        c=SQClient("127.0.0.1",self.port,1,{(0,0):"mute",(0x40,0):"level",(0,0x44):"mute",(0x4F,0x12):"level"},poll_interval=.1,query_timeout=.15)
        seen=[]
        c.subscribe((0,0),lambda: seen.append(c.values.get((0,0))))
        self.task=asyncio.create_task(c.run())
        await wait_for_condition(lambda: len(c.values)==3)
        self.assertEqual(self.mixer.writes,[])
        self.assertNotIn((0x4F,0x12),c.values)
        with self.assertRaises(SQError):
            await c.set_value((0x4F,0x12),1000)
        await c.set_value((0,0),1)
        self.assertEqual(c.values[(0,0)],1)
        await c.set_value((0x40,0),db_to_raw(-20,"linear"))
        self.assertEqual(self.mixer.writes,[((0,0),1),((0x40,0),db_to_raw(-20,"linear"))])
        await self.mixer.push((0,0),0)
        await wait_for_condition(lambda: c.values.get((0,0))==0)
        self.assertIn(1,seen)
        # TCP loss invalidates state; reconnection reads it again, without resending writes.
        for writer in list(self.mixer.clients):
            writer.close()
        await wait_for_condition(lambda: not c.connected)
        self.assertEqual(c.values,{})
        with self.assertRaises(SQError):
            await c.set_value((0,0),1)
        await wait_for_condition(lambda: len(c.values)==3)
        self.assertEqual(len(self.mixer.writes),2)
        self.assertEqual(c.values[(0,0)],0)


if __name__=="__main__":
    unittest.main()
