# unirig-gradio

Docker-Image mit [UniRig](https://github.com/VAST-AI-Research/UniRig) (automatisches Rigging per KI, MIT-Lizenz) und einer Gradio-Weboberfläche. Gedacht für gemietete GPU-Server wie vast.ai: Image starten, Browser öffnen, Modell hochladen, geriggtes GLB herunterladen. Eine Shell braucht man dafür nicht.

## Was die Oberfläche kann

**Tab 1, Riggen:** GLB, OBJ oder FBX hochladen. Das Modell wird optional auf eine Dreieckszahl reduziert (`prep_mesh.py`). Danach sagt UniRig das Skelett und die Hautgewichte vorher, und heraus kommen:
- `rigged.glb`, das Modell mit Skelett und Skinning
- `skin.fbx` und `skeleton.fbx` als Zwischenstände

**Tab 2, Animation:** ein geriggtes GLB und eine Mixamo-Animation hochladen (FBX, „Without Skin“, „In Place“). `retarget_anim.py` überträgt die Bewegung auch auf Skelette mit neutralen Knochennamen, wie UniRig sie erzeugt. Die Knochen werden über ihre Lage im Körper erkannt. Ergebnis ist `animated.glb`.

Beide Funktionen sind auch als API erreichbar: `/rig` und `/animate`, siehe „Use via API“ unten auf der Seite.

## Image

Ein Push auf `main` baut das Image per GitHub Actions und legt es unter `ghcr.io/svenkroll/unirig-gradio:latest` ab. Tags `v*` bekommen ein gleichnamiges Image-Tag.

- PyTorch 2.5.1 / CUDA 12.4
- **Läuft auf:** RTX 3090, 4090, A6000, L40S, A100, H100
- **Läuft nicht auf:** Blackwell-Karten (RTX 50xx, RTX Pro 4500/5000)
- Die UniRig-Gewichte sind ins Image eingebacken, daher kein Download beim Start.
- Größe: grob 12 bis 15 GB

## Lokal starten

```sh
docker run --gpus all -p 7860:7860 -e GRADIO_AUTH=user:passwort ghcr.io/svenkroll/unirig-gradio:latest
```

Danach http://localhost:7860 öffnen.

## vast.ai

Template anlegen:
- **Image:** `ghcr.io/svenkroll/unirig-gradio:latest`
- **Launch Mode:** „Docker ENTRYPOINT“ (startet die App direkt)
- **Docker Options:** `-p 7860:7860 -e GRADIO_AUTH=user:einsicheresPasswort`
- **GPU:** 24 GB, z. B. RTX 4090 oder 3090. 8 GB reichen für UniRig allein.
- **Disk:** mindestens 40 GB

Nach dem Start zeigt die Instanz unter „Open Ports“ die öffentliche Adresse für Port 7860. Ohne `GRADIO_AUTH` ist die Oberfläche für jeden offen, der die Adresse kennt.

Das Paket auf ghcr.io ist nach dem ersten Build privat. Für vast.ai ohne Login unter GitHub → Packages → unirig-gradio → Package settings → „Change visibility“ auf Public stellen.

## Selbsttest im Build

Beim Bauen startet `selftest/run_selftest.py` die App und ruft beide Endpunkte über die Gradio-API auf:
- **/rig:** Die Vorbereitung läuft echt, die drei UniRig-Schritte werden simuliert, weil der Build keine GPU hat. Geprüft werden Upload, Rückgabe und Downloads.
- **/animate:** komplett echt, mit einem Testskelett mit neutralen Knochennamen und einer Mixamo-artigen FBX. Das Ergebnis muss eine Animation mit Kanälen enthalten.
- **Fehlerpfad:** Eine kaputte Datei muss das Log zeigen statt eines leeren Fehlers.

Schlägt etwas davon fehl, bricht der Build ab.

## Lizenzen

- UniRig: MIT (VAST-AI-Research)
- Mixamo-Animationen: kostenlose Nutzung nach den Mixamo-Bedingungen von Adobe
