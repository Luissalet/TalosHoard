from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from talos_hoard.app import create_app


def test_compare_disk_scans_with_saved_reference(tmp_path, monkeypatch):
    data = tmp_path / "data"
    scan_root = tmp_path / "scan"
    scan_root.mkdir()
    folder = scan_root / "workbench"
    folder.mkdir()
    blueprint = folder / "blueprint.txt"
    blueprint.write_bytes(bytes(1024))

    monkeypatch.setenv("DISKHOARD_DATA_DIR", str(data / "disk"))
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")
    from diskhoard import server

    monkeypatch.setattr(server, "ST", server.State())
    port = 5220
    base = f"http://{IPv4Address(0x7F000001)}:{port}"
    app = create_app(data, port=port)
    headers = {"Authorization": f"Bearer {app.state.token}"}

    with TestClient(app, base_url=base) as client:
        client.put("/api/modules/disk", json={"enabled": True}).raise_for_status()
        assert client.get("/disk/api/scan/comparison").json()["state"] == "no_scan"

        def scan():
            result = client.post("/api/agent/call", headers=headers, json={
                "name": "disk_scan",
                "arguments": {"path": str(scan_root)},
            })
            assert result.is_success, result.text
            assert result.json()["done"]

        scan()
        assert client.get("/disk/api/scan/comparison").json()["state"] == "no_reference"
        reference = client.post("/disk/api/scan/comparison/reference").json()
        assert reference["delta"] == 0

        blueprint.write_bytes(bytes(4096))
        (scan_root / "fixture.bin").write_bytes(bytes(512))
        scan()
        report = client.get("/disk/api/scan/comparison").json()
        assert report["delta"] == 3584
        assert report["root_files_delta"] == 512
        assert [(row["name"], row["delta"]) for row in report["folders"]] == [("workbench", 3072)]
        assert {row["name"]: row["delta"] for row in report["extensions"]} == {".txt": 3072, ".bin": 512}

        via_mcp = client.post("/api/agent/call", headers=headers, json={
            "name": "disk_compare_scans", "arguments": {},
        })
        assert via_mcp.json() == report
