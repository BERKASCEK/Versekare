from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def probe() -> None:
    try:
        import winrt.runtime as rt

        names = [n for n in dir(rt) if "apart" in n.lower() or n.lower().startswith("init")]
        print("winrt.runtime:", names)
        print("init_apartment:", hasattr(rt, "init_apartment"))
    except Exception as exc:  # pragma: no cover - diagnostic only
        print("runtime probe failed:", exc)


async def main() -> None:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
    )

    manager = await MediaManager.request_async()
    print("manager:", manager)
    session = manager.get_current_session()
    if not session:
        print("no current session")
        return
    print("app:", session.source_app_user_model_id)
    props = await session.try_get_media_properties_async()
    print("title:", props.title, "| artist:", props.artist, "| album:", props.album_title)
    timeline = session.get_timeline_properties()
    print("position:", timeline.position, "end:", timeline.end_time, "last:", timeline.last_updated_time)
    playback = session.get_playback_info()
    print("status:", playback.playback_status)


if __name__ == "__main__":
    probe()
    asyncio.run(main())
