const $ = (id) => document.getElementById(id);
const app = $('app'), form = $('create'), confirmBox = $('confirm');

let texts = {}, slots = 0, characters = [], selected = null;

const text = (key, value) => (texts[key] || key).replace('%s', value ?? '');

// FiveM defines the function in the page itself, not in a page inside a page.
const resource = window.GetParentResourceName?.() ?? location.hostname.replace(/^cfx-nui-/, '');
const tell = (name, data) => fetch(`https://${resource}/${name}`, { method: 'POST', body: JSON.stringify(data ?? null) });
const preview = (gender) => tell('preview', gender);

/** Asks the client script. One question at a time: a second click finds the page inert. */
async function ask(name, data) {
    $('problem').textContent = '';
    app.inert = true;
    try {
        const result = await (await tell(name, data)).json();
        if (result.error) $('problem').textContent = result.error;
        return result;
    } finally {
        app.inert = false;
    }
}

function select(character) {
    selected = character;
    for (const card of document.querySelectorAll('.k-card[data-id]')) card.setAttribute('aria-pressed', card.dataset.id === character?.id);
    $('actions').hidden = !character;
    if (character) preview(character.gender);
}

function card(character) {
    const button = document.createElement('button');
    button.className = 'k-card';
    if (character) {
        const played = character.lastPlayed ? text('last_played', new Date(character.lastPlayed * 1000).toLocaleDateString()) : text('never_played');
        const name = document.createElement('b'), about = document.createElement('small');
        name.textContent = `${character.firstName} ${character.lastName}`;
        about.textContent = `${text('born', character.birthDate)}, ${played}`;
        button.dataset.id = character.id;
        button.onclick = () => select(character);
        button.append(name, about);
    } else {
        button.classList.add('new');
        button.textContent = text('new');
        button.onclick = () => show('create');
    }
    const item = document.createElement('li');
    item.append(button);
    return item;
}

function show(view) {
    $('choose').hidden = view !== 'choose';
    form.hidden = view !== 'create';
    $('problem').textContent = '';
    if (view === 'create') {
        form.reset();
        form.firstName.focus();
        preview(form.gender.value);
    }
}

function list(rows, id) {
    characters = rows;
    const cards = characters.map(card);
    if (characters.length < slots) cards.push(card(null));
    $('characters').replaceChildren(...cards);
    show('choose');
    select(characters.find((c) => c.id === id) || characters[0] || null);
}

form.onchange = (event) => {
    if (event.target.name === 'gender') preview(event.target.value);
};

form.onsubmit = async (event) => {
    event.preventDefault();
    const answer = await ask('create', Object.fromEntries(new FormData(form)));
    if (answer.characters) list(answer.characters, answer.selected);
};

$('back').onclick = () => list(characters, selected?.id);
$('play').onclick = () => ask('play', selected.id);
$('no').onclick = () => confirmBox.close();
$('delete').onclick = () => {
    $('question').textContent = text('delete_ask', `${selected.firstName} ${selected.lastName}`);
    confirmBox.showModal();
    $('no').focus();
};
$('yes').onclick = async () => {
    confirmBox.close();
    const answer = await ask('delete', selected.id);
    if (answer.characters) list(answer.characters);
};

window.addEventListener('message', ({ data }) => {
    if (data.action === 'close') app.hidden = true;
    if (data.action !== 'open') return;

    ({ texts, slots } = data);
    for (const element of document.querySelectorAll('[data-text]')) element.textContent = text(element.dataset.text);
    form.firstName.maxLength = form.lastName.maxLength = data.nameLength;
    form.birthDate.min = `${data.years.min}-01-01`;
    form.birthDate.max = `${data.years.max}-12-31`;
    app.hidden = false;
    list(data.characters);
});

tell('ready');
