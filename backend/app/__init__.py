import os

# Teto de pixels do decodificador do OpenCV (antes de qualquer import de cv2): evita "bombas" de descompressão.
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", "50000000")
