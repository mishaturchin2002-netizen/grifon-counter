const launchStatus = document.querySelector("#launch-status");
for (const button of document.querySelectorAll("[data-start]")) {
    button.addEventListener("click", async () => {
        button.disabled = true;
        const action = button.dataset.start;
        try {
            const response = await fetch(action, {method: "POST"});
            if (!response.ok) throw new Error("Не удалось открыть окно. Попробуй ещё раз.");
            const {started} = await response.json();
            if (action === "/start/counter") {
                launchStatus.textContent = started
                    ? "Меню счётчика открывается в отдельном окне Windows."
                    : "Меню счётчика уже запущено. Переключись на его окно.";
            } else {
                launchStatus.textContent = "В окне Wi-Fi укажи адрес сети. Там появятся адрес панели и ключ.";
            }
        } catch (error) {
            launchStatus.textContent = error.message;
        } finally {
            button.disabled = false;
        }
    });
}

const system = document.querySelector("#system");
const systemLabel = document.querySelector("#system-label");
const number = new Intl.NumberFormat("ru-RU");

function updateNumber(id, value) {
    document.getElementById(id).textContent = value == null ? "—" : number.format(value);
}

async function refreshOverview() {
    try {
        const response = await fetch("/api/overview", {signal: AbortSignal.timeout(3500)});
        if (!response.ok) throw new Error();
        const overview = await response.json();
        system.dataset.state = overview.active ? "active" : "waiting";
        if (overview.state === "reconnecting") systemLabel.textContent = "Переподключаем камеру";
        else if (!overview.active) systemLabel.textContent = "Ожидание запуска";
        else if (overview.inside == null) systemLabel.textContent = "Камера подключена. Число людей внутри неизвестно";
        else systemLabel.textContent = "Система активна. Камера подключена";
        updateNumber("today-in", overview.incoming);
        updateNumber("today-out", overview.outgoing);
        updateNumber("today-inside", overview.inside);
    } catch {
        system.dataset.state = "error";
        systemLabel.textContent = "Статус временно недоступен";
        for (const id of ["today-in", "today-out", "today-inside"]) updateNumber(id, null);
    } finally {
        setTimeout(refreshOverview, 3000);
    }
}

refreshOverview();

const settings = document.querySelector("#settings");
const settingsForm = document.querySelector("#settings-form");
const confidence = settingsForm.elements.conf;
const settingsStatus = document.querySelector("#settings-status");
const initialMessage = "Настройки вступят в силу при следующем запуске счётчика.";
const saveButton = settingsForm.querySelector("button[type=submit]");

function displayConfidence() {
    document.querySelector("#conf-value").value = number.format(Number(confidence.value));
}

confidence.addEventListener("input", displayConfidence);
document.querySelector("#close-settings").addEventListener("click", () => settings.close());

document.querySelector("#open-settings").addEventListener("click", async () => {
    settings.showModal();
    saveButton.disabled = true;
    settingsStatus.textContent = "Загружаем настройки…";
    try {
        const response = await fetch("/api/settings");
        if (!response.ok) throw new Error();
        const values = await response.json();
        confidence.value = values.conf;
        settingsForm.elements.snapshot_minutes.value = values.snapshot_minutes;
        displayConfidence();
        settingsStatus.textContent = initialMessage;
        saveButton.disabled = false;
    } catch {
        settingsStatus.textContent = "Не удалось загрузить настройки.";
    }
});

settingsForm.addEventListener("submit", async event => {
    event.preventDefault();
    saveButton.disabled = true;
    try {
        const response = await fetch("/api/settings", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                conf: Number(confidence.value),
                snapshot_minutes: Number(settingsForm.elements.snapshot_minutes.value),
            }),
        });
        if (!response.ok) {
            const result = await response.json();
            throw new Error(result.error);
        }
        settings.close();
        launchStatus.textContent = "Настройки сохранены. Они применятся при следующем запуске счётчика.";
    } catch (error) {
        settingsStatus.textContent = error.message || "Не удалось сохранить настройки.";
    } finally {
        saveButton.disabled = false;
    }
});
