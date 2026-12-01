const pipeline = document.querySelector('.pipeline');
const navigation = pipeline.querySelector('.pipeline-stage-list');
const stages = [...pipeline.querySelectorAll('.pipeline-step')];

function show(id) {
  for (const stage of stages) stage.hidden = stage.id !== id;
  for (const button of navigation.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.stage === id));
  }
}
for (const stage of stages) {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.stage = stage.id;
  button.textContent = stage.querySelector('h3').textContent;
  button.setAttribute('aria-controls', stage.id);
  button.addEventListener('click', () => show(stage.id));
  navigation.append(button);
}
navigation.hidden = false;
show(stages[0].id);

