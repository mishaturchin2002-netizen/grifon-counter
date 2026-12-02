<img src="docs/wing.png" width="54" alt="">

# Грифон Counter

Учёт проходов по видео для экстрим-парка · ИКаР-КОД 2026–2027.

**[Сайт проекта](https://mishaturchin2002-netizen.github.io/grifon-counter/)** · [Симулятор](https://mishaturchin2002-netizen.github.io/grifon-counter/demo.html) · [Испытания](https://mishaturchin2002-netizen.github.io/grifon-counter/field.html) · [Материалы](https://mishaturchin2002-netizen.github.io/grifon-counter/materials.html)

В vNext.3 оператор выбирает источник, определяет линию и зоны на кадре, запускает подсчёт и сверяет расчётную загрузку в одном окне. Проходы и корректировки сохраняются в SQLite. Локальная панель показывает график загрузки и выгружает CSV или Excel по фильтрам.

![Окно оператора во время контрольного прогона. Видеокадр пикселизирован.](docs/screenshots/operator-v3.png)

## Запуск на Windows

1. Установите Python 3.12 и скачайте ZIP репозитория через **Code → Download ZIP**.
2. В распакованной папке выполните команду в PowerShell. Она создаёт своё окружение, ставит зависимости и загружает проверенные веса YOLOv8n из релиза Ultralytics.
3. Откройте **START-vNext.3.bat**, выберите разрешённый видеофайл и нажмите **«Предпросмотр для калибровки»**. Для конкурсного показа отметьте **«Демонстрационный сеанс»**.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
```

Параметр `-Engines` устанавливает и экспортирует необязательные CPU-модели ONNX Runtime и OpenVINO. [Подробная инструкция и разметка видео](guide/installation.md).

## Как проходит кадр

```mermaid
flowchart LR
    Source["USB, файл или RTSP"] --> CV["OpenCV и YOLOv8n"]
    CV --> Track["ByteTrack и опорная точка"]
    Track --> Line["Линия, ROI и исключения"]
    Line --> DB["SQLite и расчётная загрузка"]
    DB --> Report["Локальная панель, CSV и Excel"]
```

| Модуль | Ответственность |
|---|---|
| [operator_app.py](02%20Программа/app/operator_app.py) | Окно оператора и графическая калибровка |
| [counter.py](02%20Программа/app/counter.py) | Чтение кадров, YOLOv8n и ByteTrack |
| [line_counter.py](02%20Программа/app/line_counter.py) и [count_region.py](02%20Программа/app/count_region.py) | Геометрия пересечения и области учёта |
| [event_store.py](02%20Программа/app/event_store.py) | SQLite, корректировки, резервная копия и восстановление |
| [dashboard.py](02%20Программа/app/dashboard.py) | Локальная статистика и экспорт |
| [docs](docs/) | Конкурсный сайт, симулятор и стендовые данные |

## Что подтверждено

На полном комнатном ролике из 422 кадров линейный режим vNext.3 нашёл все 6 размеченных проходов. Два дополнительных события возникли при подходе к ноутбуку. Precision — 75%, Recall — 100%, F1 — 85,7%. Повторные замеры движков заметно различались. Полная выборка и условия доступны в [публичных данных](docs/v3-results.json) и [методике](guide/validation.md). Точность на камере парка и работа с живым RTSP требуют отдельной проверки.

Проверки репозитория запускаются через [GitHub Actions](https://github.com/mishaturchin2002-netizen/grifon-counter/actions). Они покрывают Python, совпадение сценариев в браузере и программе, а также целостность ссылок сайта.

[Алгоритм](guide/algorithm.md) · [История изменений](CHANGELOG.md) · [Источники и лицензии](guide/attribution.md)
