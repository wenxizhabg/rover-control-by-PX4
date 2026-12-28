"""Gửi hình camera của xe ra trang web. Tách hẳn khỏi đường lái: hình đi bằng WebSocket riêng, nguồn hình hỏng thì vẫn lái được.

Không để hình bị trễ dồn: mỗi trang chỉ nhận hình tiếp theo sau khi báo đã hiện xong hình trước. Mạng chậm thì trang nhận
ít hình hơn, nhưng hình nào cũng là hình mới nhất. Không ai xem thì tắt hẳn nguồn hình.
"""

import asyncio
import statistics
import time

from aiohttp import WSMsgType, web

from rover .hal import CameraSource


class VehicleCamera:
    """Camera của một xe: các trang đang xem và nguồn hình chung của chúng."""

    def __init__ (self, name: str, source: CameraSource) -> None:
        self .name = name
        self ._source = source
        self ._viewers = 0

    @property
    def fps (self) -> int:
        return self ._source .fps

    @property
    def look (self) -> tuple [float, float]:
        return self ._source .pan, self ._source .tilt

    def set_fps (self, fps) -> bool:
        """Đổi số hình / giây. Trả False nếu không đổi được."""
        try:
            return self ._source .set_fps (fps)
        except Exception as error:  # tin này đi chung đường với lệnh lái, nên lỗi của camera không được lọt ra
            self ._complain (error)
            return False

    def set_look (self, pan, tilt) -> bool:
        """Đặt góc xoay camera (độ). Trả False nếu góc sai hoặc nguồn hình lỗi."""
        try:
            return self ._source .set_look (pan, tilt)
        except Exception as error:  # tin này đi chung đường với lệnh lái, nên lỗi của camera không được lọt ra
            self ._complain (error)
            return False

    async def serve (self, request: web .Request) -> web .WebSocketResponse:
        """Phục vụ một trang đang xem, tới khi trang đóng."""
        ws = web .WebSocketResponse (heartbeat = 2.0, max_msg_size = 64, timeout = 0.5)
        await ws .prepare (request)
        delays: list [float] = []
        self ._viewers += 1
        try:
            if self ._viewers == 1:
                await self ._source .start ()
            shown = 0.0
            while not ws .closed:
                # Chờ từng quãng ngắn để biết trang đã đóng, kể cả khi camera không ra hình.
                try:
                    shown, jpeg = await asyncio .wait_for (self ._source .next_frame (shown), 1.0)
                except asyncio .TimeoutError:
                    await asyncio .sleep (0.05)  # nguồn hình báo lỗi này ngay lập tức thì cũng không chiếm hết vòng lặp
                    continue
                await ws .send_bytes (jpeg)
                if (await ws .receive (timeout = 5.0)) .type != WSMsgType .TEXT:
                    break
                delays .append ((time .monotonic () - shown) * 1000)
        except (ConnectionError, asyncio .TimeoutError):
            pass  # trang đóng hoặc không trả lời
        except Exception as error:
            if not ws .closed:
                self ._complain (error)
        finally:
            self ._viewers -= 1
            if self ._viewers == 0:
                await self .stop ()
            if len (delays) >= 20:
                values = sorted (delays)
                print (
                    f"[camera] {self .name} -> {request .remote}: {len (values)} hình, từ lúc vẽ xong tới lúc trang báo đã hiện:"
                    f" trung vị {statistics .median (values):.0f} ms, p95 {values [int (len (values) * 0.95)]:.0f} ms", flush = True,
                )
        return ws

    async def stop (self) -> None:
        try:
            await self ._source .stop ()
        except Exception as error:
            self ._complain (error)

    def _complain (self, error: Exception) -> None:
        print (f"[camera] {self .name}: lỗi, vẫn lái được: {error}", flush = True)
