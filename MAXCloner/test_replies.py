import asyncio
import json
from pymax import MaxClient
from pymax.payloads import UserAgentPayload

async def main():
    with open("config.json", "r", encoding="utf-8") as f:
        config = json.load(f)
    acc = config["accounts"][0]
    client = MaxClient(
        phone=acc["phone"], token=acc["token"], work_dir="cache",
        headers=UserAgentPayload(device_type="WEB", app_version="25.12.13")
    )
    
    # We apply the same patches
    from core.cloner import _apply_patches
    _apply_patches(client)
    
    @client.on_start
    async def started():
        print("Connected")
        # Fetch history for the source chat
        try:
            chat_id = -73195561452932
            if hasattr(client, "fetch_history"):
                msgs = await client.fetch_history(chat_id, backward=10)
                for m in msgs:
                    if getattr(m, 'attaches', None):
                        print(f"MSG: {m.id} has attaches:")
                        for a in m.attaches:
                            print(f"  -> {type(a)}: {vars(a)}")
            else:
                print("No history fetch method found.")
            import sys
            sys.exit(0)
        except Exception as e:
            print("Error", e)
            
    try:
        await client.start()
    except Exception as e:
        print("Failed to start", e)

if __name__ == "__main__":
    asyncio.run(main())
