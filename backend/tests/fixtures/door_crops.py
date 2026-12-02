"""Generated pixels only; green selects the legacy fake encoder's open vote."""
from PIL import Image


def door_image(color, size=(10, 10), box=(0, 0, .5, .8)):
    image = Image.new("RGB", size, color)
    if color == (0, 255, 0):
        left, top, right, bottom = (int(v * size[i % 2]) for i, v in enumerate(box))
        width, height = right-left, bottom-top
        image.paste((15, 15, 15), (left+max(1, width//3), top,
                                  left+max(2, 2*width//3+1), bottom))
    return image
