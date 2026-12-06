import base64
from pathlib import Path
import subprocess
import sys

from PIL import Image
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "encoder"))
import imageio_ffmpeg

shelf = "--shelf" in sys.argv
frames = root / ("shelf-frames" if shelf else "frames")
frames.mkdir(exist_ok=True)
origin = "http://127.0.0.1:8766/"
frame_count = 32
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="msedge", args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport=dict(width=1200, height=720))
    def serve(route):
        name = route.request.url.removeprefix(origin) or "index.html"
        mime = "text/html" if name.endswith(".html") else "text/javascript"
        route.fulfill(path=root / name, content_type=mime)
    page.route(origin+"**", serve)
    page.goto(origin)
    page.wait_for_function("typeof window.drawRoom === 'function'")
    for index in range(frame_count):
        phase = min(1, index / 28)
        pixels, anchors = page.evaluate("""(phase) => {
            (phase.shelf ? drawShelf : drawRoom)(phase.value);
            return [document.querySelector('canvas').toDataURL('image/png'), roomAnchors()];
        }""", {"shelf": shelf, "value": phase})
        (frames / f"{index:03}.png").write_bytes(base64.b64decode(pixels.split(",")[1]))
        if index in (0, frame_count-1):
            print(index, anchors, flush=True)

subprocess.run([
    imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-framerate", "24",
    "-i", str(frames / "%03d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
    "-movflags", "+faststart", str(root / ("shelf-opening.mp4" if shelf else "book-opening.mp4")),
], check=True)
if shelf:
    Image.open(frames/f"{frame_count-1:03}.png").save(root/"shelf-opened.webp",quality=92)
    sys.exit(0)
Image.open(frames/"000.png").save(root/"reading-room.webp",quality=92)
opened = Image.open(frames/f"{frame_count-1:03}.png").convert("RGB")
opened.save(root/"book-opened.webp",quality=92)
paper = Image.new("RGB",(880,618))
for x, rect in ((0,(143,104,579,609)),(440,(620,104,1058,609))):
    page = opened.crop(rect).resize((440,618),Image.Resampling.BICUBIC)
    paper.paste(Image.blend(page,Image.new("RGB",page.size,"#fffaf0"),.70),(x,0))
paper.save(root/"book-opened-page.webp",quality=90)
