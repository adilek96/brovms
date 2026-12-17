"""YOLOX Nano COCO, official 416 px ONNX export."""
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

options = ort.SessionOptions()
options.intra_op_num_threads = 2
options.inter_op_num_threads = 1
model = Path(__file__).with_name("yolox_nano.onnx")
session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"]) if model.exists() else None
classes = """Человек|Велосипед|Автомобиль|Мотоцикл|Самолёт|Автобус|Поезд|Грузовик|Лодка|Светофор|Гидрант|Знак стоп|Паркомат|Скамейка|Птица|Кошка|Собака|Лошадь|Овца|Корова|Слон|Медведь|Зебра|Жираф|Рюкзак|Зонт|Сумка|Галстук|Чемодан|Фрисби|Лыжи|Сноуборд|Мяч|Воздушный змей|Бита|Перчатка|Скейтборд|Доска для сёрфинга|Ракетка|Бутылка|Бокал|Чашка|Вилка|Нож|Ложка|Миска|Банан|Яблоко|Бутерброд|Апельсин|Брокколи|Морковь|Хот-дог|Пицца|Пончик|Торт|Стул|Диван|Растение|Кровать|Стол|Унитаз|Телевизор|Ноутбук|Мышь|Пульт|Клавиатура|Телефон|Микроволновка|Духовка|Тостер|Раковина|Холодильник|Книга|Часы|Ваза|Ножницы|Плюшевый медведь|Фен|Зубная щётка""".split("|")
grid = np.vstack([np.indices((416//s,416//s))[::-1].reshape(2,-1).T for s in (8,16,32)])
stride = np.concatenate([np.full((416//s)**2,s) for s in (8,16,32)])[:,None]


def detect(frame,threshold=.35,extra=False):
    if session is None:
        return []
    h,w = frame.shape[:2]
    ratio = 416/max(h,w)
    nh,nw = max(1,int(h*ratio)),max(1,int(w*ratio))
    padded = np.full((416,416,3),114,np.uint8)
    padded[:nh,:nw] = cv2.resize(frame,(nw,nh))
    tensor = np.ascontiguousarray(padded.transpose(2,0,1)[None],dtype=np.float32)
    raw = session.run(None,{session.get_inputs()[0].name:tensor})[0][0]
    scores = raw[:,4]*raw[:,5:].max(1)
    ids = raw[:,5:].argmax(1)
    results = []
    for index in np.unique(ids[scores>=threshold]):
        if index not in (0,2,5,7) and not extra:
            continue
        label = "Автомобиль" if index in (2,5,7) and not extra else classes[index]
        mask = (scores>=threshold)&(ids==index)
        if not mask.any():
            continue
        centers = (raw[mask,:2]+grid[mask])*stride[mask]/ratio
        sizes = np.exp(raw[mask,2:4])*stride[mask]/ratio
        boxes = np.hstack((centers-sizes/2,sizes)).astype(int)
        conf = scores[mask]
        for i in cv2.dnn.NMSBoxes(boxes.tolist(),conf.tolist(),threshold,.45):
            x,y,bw,bh = map(int,boxes[int(i)])
            box = [max(0,x),max(0,y),min(w,x+bw),min(h,y+bh)]
            if box[2]>box[0] and box[3]>box[1]:
                results.append(dict(label=label,score=float(conf[int(i)]),box=box))
    return results
