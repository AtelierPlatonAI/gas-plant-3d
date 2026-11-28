"""Contact sheet of composed stills: 4 columns, thumbnails 540 px wide. Usage: make_contact.py out/stills t1,t2,..."""

import sys
from pathlib import Path

from PIL import Image

d = Path(sys.argv[1])
times = [float(x) for x in sys.argv[2].split(",")]
cols = 4
ims = [Image.open(d / f"comp_{int(round(t * 30)):04d}.png").convert("RGB").resize((540, 675), Image.LANCZOS) for t in times]
rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (540 * cols, 675 * rows), (20, 20, 20))
for i, im in enumerate(ims):
    sheet.paste(im, (540 * (i % cols), 675 * (i // cols)))
sheet.save(d / "contact.jpg", quality=88)
print("contact.jpg", sheet.size)
