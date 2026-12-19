"""The launch bank (plan §6.3): what Admin → IELTS queues with "Make the launch bank".

- 120 reading sets: 60 Academic and 60 General Training, twenty at each of three band levels
  (24 at launch, grown to 120 on 2026-12-19: four sets a level ran out within a week of practice);
- 120 Writing Task 2 questions: 12 topic families of 10, every essay type twice in each family;
- 30 Academic Writing Task 1 charts: 8 bar, 8 line, 7 pie, 7 table;
- 20 General Training letters: 7 formal, 7 semi-formal, 6 informal;
- 30 Speaking Part 1 topics and 60 Part 2 cue cards, each with its Part 3 discussion;
- 24 vocabulary lists: the 12 essay families, and 12 everyday topics for speaking.

Each entry has a key, kept as its request's `plan_key`, so pressing the button
again queues only what is missing (apps/ielts/making.py). The topics are ours,
chosen as the test chooses them: everyday and general, nothing a student needs
special knowledge of, nothing political or religious.
"""
from collections import namedtuple

from django.utils.text import slugify

from .kinds import ACADEMIC, BOTH, CHART, CUE_CARD, GENERAL, LETTER, PART1, READING, TASK2, VOCABULARY

Entry = namedtuple('Entry', 'key kind module band topic brief')

READING_TOPICS = {
    ACADEMIC: {
        '5-6': ('the history of the bicycle', 'how honeybees communicate', 'why people need sleep',
                'how desert plants find water',
                'how glass is made', 'the migration of the Arctic tern', 'the invention of the printing press',
                'the life cycle of a butterfly', 'why leaves change colour in autumn', 'the history of chocolate',
                'how lighthouses guided ships', 'how bridges carry heavy loads', 'how penguins survive the cold',
                'the story of the pencil', 'how rainbows form', 'the ancient Olympic Games',
                'how bats find food in the dark', 'how tea became a popular drink', 'how earthworms improve soil',
                'the history of maps'),
        '6-7': ('vertical farming in cities', 'the use of colour in advertising', 'restoring coral reefs',
                'the first paper money',
                'why some animals hibernate', 'why cities are warmer than the countryside',
                'how forests recover after fire', 'how habits are formed', 'the spread of the potato around the world',
                'why we remember some events better than others', 'the shipping container and world trade',
                'the role of fungi in forests', 'how cities manage heavy rain', 'the effects of noise on wildlife',
                'how children learn two languages', 'finding longitude at sea', 'green roofs on city buildings',
                'why people put off tasks', 'the invention of refrigeration', 'how animals use camouflage'),
        '7-8': ('microplastics in the deep ocean', 'the economics of attention', 'reviving endangered languages',
                'ice cores as records of past climate',
                'the placebo effect', 'how flocks of birds move together', 'dating the past with radiocarbon',
                'the wisdom of crowds', 'how we perceive flavour', 'light pollution and the night sky',
                'the origins of writing', 'antibiotic resistance', 'the history of standard time',
                'carbon stored in farm soils', 'why animals cooperate', 'the limits of machine translation',
                'energy from the tides', 'reading the past in tree rings', 'the problem of space debris',
                'the economics of open-source software'),
    },
    GENERAL: {
        '5-6': ('joining a community sports centre', 'the services of a city library', 'renting your first flat',
                'changes to a regional train timetable',
                "the town's recycling collection", 'registering with a local health clinic',
                'swimming lessons for adults', 'lost property at a shopping centre', 'using a city bike-sharing scheme',
                'visiting a local museum', 'evening classes at a community college', 'guest information at a hotel',
                "a weekly farmers' market", 'new parking rules in a town centre', 'a local cooking competition',
                'travelling by ferry', 'choosing a removal company', 'rules for visitors at a campsite',
                "a children's summer holiday club", "using a city's public transport card"),
        '6-7': ('health and safety rules in a warehouse', 'volunteering abroad for a summer',
                'managing money in your first job', 'a company policy on working from home',
                'induction for new staff at a supermarket', 'returning to study as an adult',
                'writing a CV that gets noticed', 'preparing for a job interview', "a company's annual leave policy",
                'handling customer complaints in a shop', 'training courses offered by an employer',
                'working night shifts safely', 'claiming travel expenses at work', 'a seasonal job at a holiday resort',
                'volunteering at a hospital', 'saving energy in a rented home', 'buying a second-hand car',
                'organising a community clean-up day', 'looking after a pet while working full-time',
                'first aid training at work'),
        '7-8': ('the rise of co-working spaces', 'giving and receiving feedback at work', 'how the weekend came to be',
                'starting a small online business',
                'the history of the paid holiday', 'working in teams across time zones',
                'how supermarkets arrange their shelves', 'the first department stores', 'mentoring at work',
                'how restaurants cut food waste', 'how commuting shaped modern towns', 'asking for a pay rise',
                'staying motivated during long study', 'the history of the postal service', 'how loyalty cards work',
                'the rise of second-hand clothes shopping', 'changing career in mid-life',
                'designing a comfortable workplace', 'speaking in public at work', 'how airlines set ticket prices'),
    },
}

ESSAY_BRIEFS = (
    ('opinion', 'Essay type: opinion ("To what extent do you agree or disagree?")'),
    ('discussion', 'Essay type: discussion ("Discuss both these views and give your own opinion.")'),
    ('advantages_disadvantages', 'Essay type: advantages and disadvantages ("Do the advantages outweigh the disadvantages?")'),
    ('problem_solution', 'Essay type: problem and solution ("What problems does this cause, and how could they be solved?")'),
    ('two_part', 'Essay type: two-part question (two direct questions about the situation)'),
)

TASK2_FAMILIES = {
    'education': (
        'university tuition fees', 'online courses and classroom learning', 'homework for primary school children',
        'teaching practical life skills at school', 'exams and continuous assessment',
        'taking a gap year before university', 'learning a foreign language from an early age',
        'choosing a university subject for a career or for interest', 'school uniforms',
        "teachers' pay and the quality of teaching"),
    'technology': (
        'smartphones for young children', 'social media and real friendships', 'artificial intelligence and jobs',
        'a cashless society', 'personal data and online privacy', 'video games and young people',
        'robots caring for older people', 'relying on navigation apps', "children's screen time",
        'technology in the classroom'),
    'environment': (
        'plastic packaging', 'individuals or governments tackling climate change', 'protecting endangered animals',
        'cheap flights and the environment', 'the cost of renewable energy', 'water shortages in growing cities',
        'fast fashion and clothing waste', 'eating less meat', 'recycling required by law',
        'protecting forests and farmland from building'),
    'health': (
        'taxing sugary drinks', 'public health and personal responsibility', 'healthcare for an ageing population',
        'physical education in schools', 'stress and mental health at work', 'free healthcare for everyone',
        'fast food and family eating habits', 'public sports facilities', 'sleep and long working hours',
        'health information on the internet'),
    'work': (
        'salary or job satisfaction', 'staying with one employer for life', 'a four-day working week',
        'young people starting their own businesses', 'raising the retirement age', 'unpaid internships',
        'women in senior management', 'working abroad for a few years', 'automation in factories and offices',
        'working from home or in an office'),
    'cities': (
        'banning private cars from city centres', 'free public transport', 'moving from the countryside to cities',
        'high-rise housing', 'cycling in cities', 'traffic congestion', 'preserving historic buildings',
        'noise in cities', 'building new airports', 'parks and public spaces in cities'),
    'crime': (
        'prison or rehabilitation for offenders', 'young offenders and their parents',
        'security cameras in public places', 'community service instead of prison', 'online fraud',
        'longer prison sentences', 'preventing crime through education', 'crime stories in the news',
        'former offenders finding work', 'fines that depend on income'),
    'media': (
        'advertising aimed at children', 'the influence of celebrities on young people',
        'getting news from social media', 'false information online', 'serious news or entertainment',
        'public funding for national television', 'online influencers and advertising',
        'the private lives of famous people', 'the decline of local newspapers', 'advertising in public places'),
    'culture': (
        'global brands and local culture', 'tourism and local communities', 'English as a global language',
        'keeping traditional customs alive', 'hosting international sports events', 'foreign films and local cinema',
        'government funding for museums and heritage', 'learning about other cultures through travel',
        'studying abroad', 'free entry to museums'),
    'family': (
        'grandparents looking after grandchildren', 'smaller families', 'giving children independence',
        'young adults living with their parents', 'caring for elderly parents at home or in care homes',
        'sharing housework between partners', 'children and pocket money', 'volunteering in the community',
        'knowing your neighbours', 'working parents and their children'),
    'economy': (
        'spending on the arts or on hospitals', 'taxes on high incomes', 'spending on space exploration',
        'buying more than we need', 'online shopping and town centres', 'a minimum wage',
        'the salaries of sports stars', 'depending on tourism for income', 'public libraries in the digital age',
        'aid to poorer countries'),
    'science': (
        'animal testing for medical research', 'genetically modified crops', 'funding for basic science',
        "scientists' responsibility for their discoveries", 'science for every school student',
        'longer life expectancy', 'zoos and conservation', 'space tourism', 'public trust in experts',
        'the most important inventions of the last century'),
}

CHART_TOPICS = {
    'bar': ('household energy use by purpose in houses and flats', 'how students travel to university in three cities',
            'library visits by age group', 'weekly hours of sport by age group',
            'sales of three drinks in a café chain', 'reasons people gave for moving to a city',
            "teenagers' daily screen time by activity", 'recycling rates of four materials in two countries'),
    'line': ('international tourist arrivals in three countries, 2000–2020',
             'car and bicycle commuting in a city over 30 years',
             'electricity from coal, gas and solar power, 2005–2025', 'average house prices in two cities',
             'online and in-store retail sales over a decade', 'visitors to a seaside town by month',
             'mobile and landline phone subscriptions, 1995–2020', 'water use in a town across a typical day'),
    'pie': ("a university's spending in one year", "a family's monthly budget",
            "a country's sources of electricity in one year", 'how students spend a typical weekday',
            'causes of household food waste', 'reasons tourists visit a city', "how a town's land is used"),
    'table': ('overseas students at five universities', 'weekly working hours in six countries',
              'the price of a cup of coffee in five cities, 2015 and 2025', 'households with home internet by region',
              'visitors to four museums over three years', 'cinema tickets sold by type of film',
              'average commuting time in six cities'),
}

LETTER_TOPICS = {
    'formal': ('applying for a part-time job at a hotel', 'noise from building work near your home',
               'a mistake on your electricity bill', 'asking a college about an evening course',
               'something you left on a train', 'an online order that arrived late and damaged',
               'repairs needed in your rented flat'),
    'semi_formal': ('asking your manager for time off for a family event', 'a shared parking space with a neighbour',
                    'thanking a former teacher who helped you', 'handing over your work to a colleague before a trip',
                    'asking your landlord whether you may keep a pet', 'inviting colleagues to a farewell lunch',
                    'missing a meeting of a club you belong to'),
    'informal': ('inviting a friend to visit your town', 'recommending a holiday destination to a friend',
                 "apologising for missing a friend's birthday", 'asking a friend for advice on buying a laptop',
                 'telling a friend about your new job', 'thanking a friend who looked after your home'),
}

PART1_TOPICS = (
    'your hometown', 'your home', 'work or studies', 'weekends', 'food', 'music', 'reading', 'sport and exercise',
    'the weather', 'shopping', 'friends', 'family celebrations', 'public transport', 'holidays', 'mobile phones',
    'photographs', 'films', 'art', 'the internet', 'birthdays', 'gifts', 'neighbours', 'parks', 'sleep', 'mornings',
    'clothes and fashion', 'learning languages', 'colours', 'handwriting', 'museums',
)

CUE_CARD_TOPICS = (
    # people
    'a person who has inspired you', 'a teacher you remember well', 'a family member you admire',
    'a friend you have known for a long time', 'a person who is very good at their job',
    'an older person you enjoy talking to', 'a neighbour who has helped you', 'a person who taught you a skill',
    'a person who always has good ideas', 'a young person you know who works hard',
    # places
    'a place in your town you like to visit', 'a city you would like to visit', 'a quiet place where you spend time',
    'a park or garden you enjoy', 'a historic building in your country', 'a restaurant you enjoyed eating at',
    'a shop you often go to', 'a place near water you enjoy visiting', 'a home you would like to live in',
    'a place where you studied or worked',
    # things
    'a gift you received that was special', 'a piece of technology you find useful', 'a book you enjoyed reading',
    'an item of clothing you like wearing', 'something you bought recently and are happy with',
    'a photograph you like', 'a piece of furniture in your home', 'an old object your family has kept',
    'a toy you liked as a child', 'an app you use every day',
    # events and experiences
    'a celebration you enjoyed', 'a journey you remember well', 'a time you helped someone',
    'a time you learned something new outside school', 'a time you were very busy', 'a time you changed your mind',
    'a time you waited for something', 'a time you got lost', 'a holiday you enjoyed',
    'a sports event you watched or took part in', 'a good decision you made', 'a time you received good news',
    'a time you tried a new food', 'a time you had to be patient', 'a time you worked in a team',
    'a problem you solved', 'an outdoor activity you enjoyed', 'a time you taught someone something',
    'a time the weather changed your plans', 'an achievement you are proud of',
    # media, plans and ideas
    'a film you enjoyed', 'a song or piece of music that is special to you', 'a website you visit often',
    'a television programme you like', 'an advertisement you remember', 'a goal you hope to achieve',
    'a skill you learned as an adult', 'a habit you would like to change', 'a rule you think is useful',
    'a job you would like to do in the future',
)

VOCABULARY_TOPICS = {
    '6.5-7.5': tuple(TASK2_FAMILIES),
    '5.5-6.5': ('travel and tourism', 'food and cooking', 'sport and fitness', 'the arts', 'money and shopping',
                'housing and home', 'weather', 'personality and feelings', 'describing people',
                'hobbies and free time', 'describing changes and trends', 'linking ideas in essays'),
}
# A writing question or a speaking topic is the same at every level; its model answers are band 8 (7–8 spoken).
OPEN_BAND = '5-8'


def _key(kind, module, topic):
    return f'{kind}-{module}-{slugify(topic)}'[:80]


def entries():
    """Every entry of the launch bank, in the order it is made: reading, writing, speaking, vocabulary."""
    found = []
    for module, levels in READING_TOPICS.items():
        for band, topics in levels.items():
            found += [Entry(_key(READING, module, topic), READING, module, band, topic, '') for topic in topics]
    for family, topics in TASK2_FAMILIES.items():
        for index, topic in enumerate(topics):
            essay_type, brief = ESSAY_BRIEFS[index % len(ESSAY_BRIEFS)]
            found.append(Entry(_key(TASK2, family, topic), TASK2, BOTH, OPEN_BAND, topic, brief))
    for chart_type, topics in CHART_TOPICS.items():
        found += [Entry(_key(CHART, ACADEMIC, topic), CHART, ACADEMIC, OPEN_BAND, topic, f'Chart type: {chart_type}')
                  for topic in topics]
    for tone, topics in LETTER_TOPICS.items():
        found += [Entry(_key(LETTER, GENERAL, topic), LETTER, GENERAL, OPEN_BAND, topic, f'Tone: {tone}')
                  for topic in topics]
    found += [Entry(_key(PART1, BOTH, topic), PART1, BOTH, OPEN_BAND, topic, '') for topic in PART1_TOPICS]
    found += [Entry(_key(CUE_CARD, BOTH, topic), CUE_CARD, BOTH, OPEN_BAND, topic, '') for topic in CUE_CARD_TOPICS]
    for band, topics in VOCABULARY_TOPICS.items():
        found += [Entry(_key(VOCABULARY, BOTH, topic), VOCABULARY, BOTH, band, topic, '') for topic in topics]
    return found
