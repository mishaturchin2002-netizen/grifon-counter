# GRIFON Counter

Счётчик проходов по видео для экстрим-парка · ИКаР-КОД 2026/27

Для выбранного прохода используются существующая или серийная камера, компьютер, питание и локальная сеть. Место камеры и способ установки согласуются с парком.

[![Project checks](https://github.com/mishaturchin2002-netizen/grifon-counter/actions/workflows/checks.yml/badge.svg)](https://github.com/mishaturchin2002-netizen/grifon-counter/actions/workflows/checks.yml)

[**Конкурсный сайт**](https://mishaturchin2002-netizen.github.io/grifon-counter/) · [О проекте и парке](https://mishaturchin2002-netizen.github.io/grifon-counter/about.html) · [**Симулятор**](https://mishaturchin2002-netizen.github.io/grifon-counter/demo.html) · [Материалы к защите](https://mishaturchin2002-netizen.github.io/grifon-counter/materials.html)

![Большие Айские притёсы](docs/ay-cliffs.webp)

Фото: [Datrushkevich](https://commons.wikimedia.org/wiki/File:Большие_Притесы_на_реке_Ай.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Уменьшено и перекодировано в WebP.

| Часть проекта | Что открывать |
| --- | --- |
| Программа на Windows | Камера или видео, калибровка, локальная панель и XLSX |
| Сайт для жюри | Шесть сценариев, схемы и результаты стенда |
| Репозиторий | Исходники, документация, сценарии и проверки |

## Что уже работает

| Возможность | Как показать |
| --- | --- |
| Вход, выход, загрузка | Сделайте проход в каждую сторону, затем пройдите рядом с линией |
| Профили калибровки | Поставьте две точки, отметьте внутреннюю сторону, сохраните профиль |
| Камера или видеофайл | Выберите источник в меню запуска |
| История и отчёты | Откройте панель, укажите период и скачайте Excel |

Учебная симуляция открывается в браузере без установки. На прототипе проверили одиночные проходы, движение около линии, пробный сценарий с двумя людьми и запуск с видеофайлом. Точность на установленной камере парка предстоит измерить.

## Быстрый запуск · Windows

1. Установите **Python 3.12** и скачайте проект целиком через **Code → Download ZIP**.
2. Распакуйте ZIP. В папке `02 Программа/app` выполните `setup.bat`.
3. Откройте `run_grifon.bat`, выберите источник и профиль. Сохраните калибровку и начните подсчёт.
4. Нажмите **Q** или **Esc** в окне счётчика, чтобы закончить сеанс. Журналы появятся в `03 Журналы и отчёты`.

При первом запуске YOLO загружает веса. Для просмотра на телефоне откройте в локальной панели «Подключить телефон» и следуйте инструкции.

[Подробная инструкция и диагностика](guide/installation.md)

## Как система считает проходы

[![Концептуальная иллюстрация движения вдоль рамок и линии](docs/tracking-concept.webp)](https://mishaturchin2002-netizen.github.io/grifon-counter/system.html#data-flow)

[**Разобрать по этапам →**](https://mishaturchin2002-netizen.github.io/grifon-counter/system.html#data-flow) · [Симулятор траекторий](https://mishaturchin2002-netizen.github.io/grifon-counter/demo.html) · [Сравнение 54 наборов настроек](https://mishaturchin2002-netizen.github.io/grifon-counter/field.html#study)

| Этап | Что передаём дальше | Код |
| --- | --- | --- |
| Кадр | Рамки людей и опорные точки | [counter.py](02%20Программа/app/counter.py) |
| Трек | Координаты и временный ID | [цикл YOLO и ByteTrack](02%20Программа/app/counter.py) |
| Событие | Направление подтверждённого перехода | [line_counter.py](02%20Программа/app/line_counter.py) |
| Отчёт | CSV, отчёт за период и Excel | [stats.py](02%20Программа/app/stats.py) · [dashboard.py](02%20Программа/app/dashboard.py) |


![Поток данных от видео до отчёта](docs/architecture.svg)

YOLOv8n находит людей, ByteTrack присваивает временные ID, а LineCounter подтверждает переход по обе стороны конечного отрезка. Полоса вокруг линии помогает отсеять колебания опорной точки. События сохраняются по сеансам.

## Карта исходников

| Файл | За что отвечает |
| --- | --- |
| [counter.py](02%20Программа/app/counter.py) | Чтение кадров, YOLOv8n, ID ByteTrack и цикл обработки |
| [line_counter.py](02%20Программа/app/line_counter.py) | Сторона линии, фильтр колебаний и подтверждение пересечения |
| [calibrate_line.py](02%20Программа/app/calibrate_line.py) | Настройка линии и определение внутренней стороны |
| [profile_launcher.py](02%20Программа/app/profile_launcher.py) | Хранение профилей и запуск выбранного источника |
| [stats.py](02%20Программа/app/stats.py) | Журналы сеансов и HTML-отчёт |
| [dashboard.py](02%20Программа/app/dashboard.py) | Локальная веб-панель и выгрузка Excel |
| [docs](docs/) | Сайт для жюри, схемы и учебная симуляция |

## Как считать точность

Сначала вручную отмечаем время и направление проходов на контрольной записи. Затем прогоняем её через счётчик с сохранённой калибровкой и сопоставляем события. Отдельно считаем пропуски, лишние события и ошибки направления. ID ByteTrack существует в рамках трека, а значение «Внутри» зависит от начальной загрузки и полноты регистрации проходов.

![Вариант ракурса и расположения контрольной линии](docs/installation.svg)


## Документация и проверки

- [Алгоритм и источники ошибок](guide/algorithm.md)
- [Методика и результаты стенда](guide/validation.md)
- [Установка и диагностика](guide/installation.md)
- [Зависимости, источники и лицензии](guide/attribution.md)

[Учебные координаты](docs/scenarios.json) используются в симуляторе и в проверках Python и JavaScript. В этих сценариях YOLO и ByteTrack не запускаются. Просмотреть [запуски проверок](https://github.com/mishaturchin2002-netizen/grifon-counter/actions/workflows/checks.yml).

```powershell
python -B -m unittest discover -s '02 Программа/app' -p 'test_*.py' -v
python -B -m unittest discover -s tests -p 'test_*.py' -v
node --test tests/browser-counter.test.mjs
```

## Интерфейсы программы

| Калибровка линии на учебной сетке | Локальная панель |
| --- | --- |
| ![Настройка линии](docs/screenshots/calibration.png) | ![Фильтры и статистика посещаемости](docs/screenshots/dashboard.png) |

Цифры на скриншоте панели показывают устройство интерфейса. Полевую точность нужно измерить по ручной разметке записи парка.
