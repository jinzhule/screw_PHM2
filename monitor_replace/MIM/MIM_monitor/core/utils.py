import os
import sys
import cv2
from core.config import BASE_DIR

def get_resource_path(relative_path):
    """ 获取内部资源路径 (_MEIPASS 指向解压后的临时文件夹) """
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(BASE_DIR, 'resources', relative_path)

def imwrite_unicode(path, img):
    """ 解决 OpenCV 不支持中文路径写入的问题 """
    ext = os.path.splitext(path)[1]
    success, encoded_img = cv2.imencode(ext, img)
    if success:
        encoded_img.tofile(path)
    return success