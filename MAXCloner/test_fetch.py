import asyncio
import json
from pymax import MaxClient
from pymax.payloads import UserAgentPayload
from core.cloner import _apply_patches

async def main():
    with open("config.json", "r", encoding="utf-8") as f:
        config = json.load(f)
    acc = config["accounts"][0]
    client = MaxClient(
        phone=acc["phone"], token=acc["token"], work_dir="cache",
        headers=UserAgentPayload(device_type="WEB", app_version="25.12.13")
    )
    _apply_patches(client)
    
    @client.on_start
    async def started():
        msgs = await client.fetch_history(config.get("source_id", -73195561452932), backward=5)
        for msg in msgs:
            if getattr(msg, "attaches", None):
                for a in msg.attaches:
                    print("--- ATTACH ---")
                    atype = type(a).__name__
                    print("TYPE:", atype)
                    print("VARS:", vars(a))
                    print("-------------")
        import sys
        sys.exit(0)

    print("Connecting...")
    try:
        await client.start()
    except Exception as e:
        pass

if __name__ == "__main__":
    asyncio.run(main())
