"""The IELTS services as the catalogue names them, and the writing tasks the examiner checks.

`ielts.writing_check` is one of the week's AI documents (apps/core/allowance.py
counts AI_IDS with the generation services), runs on the AI worker lane, and
is executed here (execution.py) rather than by the studio. `ielts.mock_exam`
is one too: starting a mock holds the place, and the job that marks it counts
(apps/ielts/mocks.py). `ielts.library` is the bank's PDFs: each one downloaded
is one of the week's file tasks (IeltsDownload), never an AI document.
"""
from .kinds import CHART, LETTER, TASK2

WRITING = 'ielts.writing_check'
MOCK = 'ielts.mock_exam'
LIBRARY = 'ielts.library'
# Counted with the AI documents, never as a file task.
AI_IDS = frozenset({WRITING, MOCK})
IDS = frozenset({WRITING, MOCK, LIBRARY})
# The library files a download counts for: a chart picture is shown on a screen, not taken away.
DOWNLOAD_PARTS = ('sheet', 'key')

# The tasks a student's writing answers: the bank kind its questions come
# from, the words the test asks for, and the module it belongs to.
TASKS = {
    'task2': {'kind': TASK2, 'min_words': 250, 'minutes': 40, 'modules': ('academic', 'general'),
              'criterion': 'task_response', 'label': 'Writing Task 2'},
    'task1_academic': {'kind': CHART, 'min_words': 150, 'minutes': 20, 'modules': ('academic',),
                       'criterion': 'task_achievement', 'label': 'Writing Task 1 (Academic)'},
    'task1_general': {'kind': LETTER, 'min_words': 150, 'minutes': 20, 'modules': ('general',),
                      'criterion': 'task_achievement', 'label': 'Writing Task 1 (General Training)'},
}
TASK_OF_KIND = {spec['kind']: task for task, spec in TASKS.items()}

# The four criteria, in the order the report shows them. The first is named
# for the task: Task Achievement for Task 1, Task Response for Task 2.
CRITERIA = ('task', 'coherence', 'lexical', 'grammar')

# Below this an answer is not checked at all: nothing to mark, nothing counted.
MIN_WORDS = 50
# Above this it is not an IELTS answer (Task 2 answers rarely pass 400).
MAX_WORDS = 1200
MAX_ESSAY_CHARS = 9000
MAX_QUESTION_CHARS = 2000
MIN_QUESTION_CHARS = 20
