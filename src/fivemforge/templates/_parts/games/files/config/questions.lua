-- The quiz. Only the server reads this file: put your own questions in, the FIRST answer is the right one. Two to four answers.
Config.QuestionsPerRound = 10
Config.AnswerSeconds = 15

---@type { text: string, answers: string[] }[]
Config.Questions = {
    { text = 'Which planet is the largest of our solar system?', answers = { 'Jupiter', 'Saturn', 'Neptune', 'Earth' } },
    { text = 'How many players of one team stand on the field in football?', answers = { '11', '9', '10', '12' } },
    { text = 'What does a red light with a green arrow to the right allow?', answers = { 'Turning right', 'Going straight', 'Parking', 'Turning round' } },
    { text = 'Which metal is liquid at room temperature?', answers = { 'Mercury', 'Lead', 'Tin', 'Zinc' } },
    { text = 'What is measured in decibels?', answers = { 'Loudness', 'Weight', 'Light', 'Speed' } },
    { text = 'Which animal sleeps standing up?', answers = { 'Horse', 'Dog', 'Bear', 'Cat' } },
    { text = 'How many hearts does an octopus have?', answers = { 'Three', 'One', 'Two', 'Four' } },
    { text = 'Which ocean is the largest?', answers = { 'Pacific', 'Atlantic', 'Indian', 'Arctic' } },
    { text = 'What do bees collect to make honey?', answers = { 'Nectar', 'Water', 'Leaves', 'Seeds' } },
    { text = 'Which instrument has 88 keys?', answers = { 'Piano', 'Accordion', 'Organ', 'Harpsichord' } },
    { text = 'What is the freezing point of water in degrees Celsius?', answers = { '0', '32', '-10', '4' } },
    { text = 'Which gas do plants take out of the air?', answers = { 'Carbon dioxide', 'Oxygen', 'Nitrogen', 'Helium' } },
    { text = 'How many sides does a hexagon have?', answers = { 'Six', 'Five', 'Seven', 'Eight' } },
    { text = 'Which country gave the world the sauna?', answers = { 'Finland', 'Japan', 'Italy', 'Canada' } },
    { text = 'What do you call a group of lions?', answers = { 'A pride', 'A pack', 'A herd', 'A flock' } },
    { text = 'Which part of a car turns fuel into motion?', answers = { 'Engine', 'Gearbox', 'Radiator', 'Alternator' } },
    { text = 'Which colour do you get from blue and yellow paint?', answers = { 'Green', 'Purple', 'Orange', 'Brown' } },
    { text = 'How long does light need from the sun to the earth?', answers = { 'About 8 minutes', 'About 8 seconds', 'About a day', 'About an hour' } },
    { text = 'Which bird cannot fly?', answers = { 'Penguin', 'Pigeon', 'Swan', 'Owl' } },
    { text = 'What is the hardest natural material?', answers = { 'Diamond', 'Granite', 'Steel', 'Quartz' } },
    { text = 'How many strings does a violin have?', answers = { 'Four', 'Five', 'Six', 'Three' } },
    { text = 'Which desert is the largest hot one?', answers = { 'Sahara', 'Gobi', 'Mojave', 'Kalahari' } },
    { text = 'What is baked from dough and always has a hole?', answers = { 'Bagel', 'Croissant', 'Baguette', 'Muffin' } },
    { text = 'Which bone protects the brain?', answers = { 'Skull', 'Spine', 'Rib', 'Pelvis' } },
}
