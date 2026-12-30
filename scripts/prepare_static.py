"""One-off, run locally: turns source images into the small inputs build_profile.py needs.

    python scripts/prepare_static.py <formal-photo.png> <portfolio-assets/projects dir>

Writes assets/src/: portrait.txt (ASCII portrait), avatar.jpg, shots/*.jpg,
badges/*.png and icons/*.svg. Needs Pillow, numpy, scikit-image and rembg;
build_profile.py itself needs only the standard library.
"""
import sys, pathlib, urllib.request
import numpy as np
from PIL import Image, ImageFilter

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "src"
photo, shots_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for d in ("shots", "badges", "icons"):
    (SRC / d).mkdir(parents=True, exist_ok=True)


def fetch(url):
    # curl rather than urllib: some CDNs reset Python's TLS handshake
    import subprocess
    r = subprocess.run(["curl", "-sSfL", "--retry", "4", "--retry-all-errors", "--retry-delay", "2", "--max-time", "40", "-A", "profile-readme-builder", url], capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="ignore").strip())
    return r.stdout


# ---------------------------------------------------------------- ASCII portrait
from rembg import remove
from skimage import exposure

im = Image.open(photo).convert("RGB")
cut = remove(im).crop((170, 40, 880, 900))
alpha = np.asarray(cut.split()[-1]).astype(float) / 255
src = cut.convert("RGB").filter(ImageFilter.UnsharpMask(radius=6, percent=160, threshold=2))
lum = np.asarray(src.convert("L")).astype(float) / 255
# blend in local contrast so eyes, brows and lips separate from the skin
lum = 0.55 * lum + 0.45 * exposure.equalize_adapthist(lum, kernel_size=96, clip_limit=0.012)
inside = alpha > 0.5
lo, hi = np.percentile(lum[inside], [3, 97])
lum = np.clip((lum - lo) / (hi - lo), 0, 1) ** 0.9

COLS, CW_OVER_LH = 64, 0.6
h, w = alpha.shape
ROWS = int(COLS * (h / w) * CW_OVER_LH)
L = np.asarray(Image.fromarray((lum * 255).astype(np.uint8)).resize((COLS, ROWS), Image.BOX)).astype(float) / 255
A = np.asarray(Image.fromarray((alpha * 255).astype(np.uint8)).resize((COLS, ROWS), Image.BOX)).astype(float) / 255
RAMP = " .,:;i1tfLCG08@"
rows = []
for y in range(ROWS):
    rows.append("".join(" " if A[y, x] < 0.4 else RAMP[1 + int(L[y, x] * (len(RAMP) - 2))] for x in range(COLS)).rstrip())
(SRC / "portrait.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
print("portrait", COLS, "x", ROWS)

# ---------------------------------------------------------------- avatar (head and shoulders, square)
w0, h0 = im.size
av = im.crop((int(w0 * .16), int(h0 * .02), int(w0 * .84), int(h0 * .02) + int(w0 * .68)))
av.resize((240, 240), Image.LANCZOS).save(SRC / "avatar.jpg", "JPEG", quality=82, optimize=True)

# ---------------------------------------------------------------- project screenshots
for slug in ("hydrosentinel", "pactpop", "lens", "ventie", "pinkbooth", "claude-foundations-reviewer", "petalreach"):
    p = next((shots_dir / f"{slug}{ext}" for ext in (".webp", ".jpg", ".png") if (shots_dir / f"{slug}{ext}").exists()))
    Image.open(p).convert("RGB").resize((560, 350), Image.LANCZOS).save(SRC / "shots" / f"{slug}.jpg", "JPEG", quality=74, optimize=True)

# ---------------------------------------------------------------- credential badges
BADGES = {
    "claude-pro": "https://images.credly.com/images/7583afbc-4aab-4c7d-8af4-d9af72786ab3/linkedin_thumb_blob",
    "claude-foundations": "https://images.credly.com/images/f2040db3-3904-4240-8966-e87b1510bea0/linkedin_thumb_blob",
    "aws-ccp": "https://images.credly.com/images/00634f82-b07f-4bbd-a6bb-53de397fc3a6/image.png",
}
import io
for name, url in BADGES.items():
    b = Image.open(io.BytesIO(fetch(url))).convert("RGBA")
    b.thumbnail((160, 160), Image.LANCZOS)
    b.save(SRC / "badges" / f"{name}.png", optimize=True)

# ---------------------------------------------------------------- stack icons (Simple Icons, CC0)
ICONS = ["python", "typescript", "javascript", "php", "rust", "go", "anthropic", "langchain", "pytorch",
         "tensorflow", "scikitlearn", "huggingface", "ollama", "nextdotjs", "react", "nodedotjs", "fastapi",
         "laravel", "flutter", "astro", "tailwindcss", "postgresql", "supabase", "docker", "vercel",
         "googlecloud", "figma", "git", "githubcopilot", "stellar", "sui"]
ICONS += ["googlegemini", "meta", "crewai", "modelcontextprotocol", "mlflow", "pandas", "numpy", "jupyter", "openjdk", "dart",
          "cplusplus", "html5", "css", "express", "flask", "threedotjs", "gsap", "zod", "vite", "github", "opentelemetry",
          "grafana", "mysql", "mongodb", "drizzle", "prisma", "paypal", "telegram", "ffmpeg", "vitest", "googlebigquery",
          "looker", "knime", "internetcomputer", "neon",
          "googlecolab", "kaggle", "nvidia", "weightsandbiases", "bootstrap"]
for slug in ICONS:
    try:
        (SRC / "icons" / f"{slug}.svg").write_bytes(fetch(f"https://cdn.simpleicons.org/{slug}"))
    except Exception as e:  # icon no longer in Simple Icons: build_profile falls back to a text chip
        print("icon missing:", slug, e)
print("done")
