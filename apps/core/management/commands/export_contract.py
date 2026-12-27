"""Export the versioned public JSON contract independently from staff routes."""
import hashlib
import json
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand

S={'type':'string'}
I={'type':'integer','minimum':0}
B={'type':'boolean'}
UUID={'type':'string','format':'uuid'}
DT={'type':'string','format':'date-time'}
# A draft a file was made from, and the files a change of it needs, are kept until the customer deletes them: no expiry.
KEPT_DT={'type':['string','null'],'format':'date-time','description':'When it is deleted; null when it is kept until the customer deletes it: a draft a document, deck or CV was made from, and the files a change of it needs.'}
# A file kept as an AI document's source is still opened and downloaded for its own day only, as any file is: 24 hours, or to the end of the latest task it went into (apps/studio/keeping.served_until).
SERVED_DT={'type':['string','null'],'format':'date-time','description':'When the file stops being downloaded. A result kept as the source of an AI document is downloaded for its own day only, as any file is (24 hours, or to the end of the latest task it went into): this is when that day ends, and its `state` is `expired` after it, though it is still stored for changing that document.'}
def obj(properties,required=()): return {'type':'object','properties':properties,'required':list(required)}
def arr(items): return {'type':'array','items':items}
def ref(name): return {'$ref':f'#/components/schemas/{name}'}
def _slide_fields():
    from apps.studio.layouts import AUTO, LAYOUT_IDS
    return {'layout':{'type':'string','enum':[AUTO,*LAYOUT_IDS]},
            'items':arr(obj({'label':{'type':'string'},'text':{'type':'string'},'value':{'type':'string'}})),
            'columns':arr({'type':'string'}),'image_query':{'type':'string'}}

def ielts_schema(models, endpoint, paths):
    """The IELTS hub (apps/ielts/views.py). Every route is `feature_unavailable` (409) unless `/ielts/config` says available."""
    from apps.ielts.features import TASKS
    from apps.ielts.kinds import KINDS, SKILLS
    from apps.ielts.views import TARGETS
    band={'type':['string','null'],'description':'A band as students write it: `6.0`, `6.5`.'}
    task={'enum':list(TASKS)}
    language={'enum':['en','uz','ru']}
    windows=['month','quarter','later','unbooked']
    gate='Refused with `feature_unavailable` (409) unless `/ielts/config` says `available`.'
    models['IeltsProfile']=obj({'module':{'enum':['academic','general',None]},'target_band':band,'exam_window':{'enum':[*windows,None]},
                                'feedback_language':{'enum':['en','uz','ru',None],'description':'Null: the account\'s own language.'},'onboarded':B},
                               ['module','target_band','exam_window','feedback_language','onboarded'])
    models['IeltsItem']=obj({'slug':S,'kind':{'enum':list(KINDS)},'skill':{'enum':list(SKILLS)},'label':S,'module':{'enum':['academic','general','both']},
                             'band':{**S,'description':'`6`, or a range `5.5–6.5`.'},'topic':S,'title':S,'has_key':B,'has_picture':B,
                             'task':{'enum':[*TASKS,None],'description':'The writing task an essay on this item is checked as; null for other kinds.'},
                             'question':{'type':['string','null'],'description':'Only on `/ielts/library/{slug}` and `/ielts/questions/random`: the question as the student reads it, a chart being read off its picture.'},
                             'picture_text':{**S,'description':'Only where `question` is: a chart\'s data written out, for the picture\'s `alt`. Empty when there is no picture.'}},
                            ['slug','kind','skill','label','module','band','topic','title','has_key','has_picture','task'])
    models['IeltsEssayRead']=obj({'id':UUID,'purpose':{'enum':['essay','question']},'status':{'enum':['queued','reading','done','failed']},
                                  'ahead':{**I,'description':'Reads that finish before this one starts.'},
                                  'error':{'type':['string','null'],'description':'Why a failed read failed: `ielts_nothing_read`, `ielts_not_writing`, `unsupported_file`, `file_unavailable`, `provider_failed`, `provider_not_configured`, `reader_error`, `reader_interrupted`.'},
                                  'text':{'type':['string','null'],'description':'Once done: the writing as read, paragraphs kept, `[?]` for each word that could not be read. Shown to the student to confirm or correct before a check.'},
                                  'words':I,'unreadable':I,'created_at':DT},['id','purpose','status','ahead','error','text','words','unreadable','created_at'])
    issue=obj({'quote':S,'start':I,'end':I,'n':{**I,'description':'The note\'s number in the marked essay.'},'correction':S,'explanation':S},['quote','start','end','n','correction','explanation'])
    criterion=obj({'key':{'enum':['task','coherence','lexical','grammar']},'name':{'enum':['task_response','task_achievement','coherence','lexical','grammar']},
                   'band':{'type':'integer','minimum':0,'maximum':9},'reasons':arr(S),'issues':arr(issue)},['key','name','band','reasons','issues'])
    feedback=obj({'criteria':arr(criterion),'fix_first':arr(S),'vocabulary':arr(obj({'used':S,'better':S,'example':S},['used','better','example'])),
                  'rewrite':arr(S),'summary':S,'progress':arr(S),'flags':obj({'off_topic':B,'memorised':B,'not_english':B},['off_topic','memorised','not_english']),
                  'under_length':{'type':'integer','minimum':0,'maximum':2,'description':'Bands the task criterion lost for being under the task\'s words.'},'language':language},
                 ['criteria','fix_first','vocabulary','rewrite','summary','progress','flags','under_length','language'])
    models['IeltsAttempt']=obj({'id':UUID,'task':task,'label':S,'status':{'enum':['scoring','done','failed']},'words':I,'overall':band,
                                'scores':{'type':'object','description':'Whole bands by criterion: `task`, `coherence`, `lexical`, `grammar`.'},'target_band':band,
                                'item_slug':{'type':['string','null']},'job_id':{'type':['string','null'],'format':'uuid'},'previous_id':{'type':['string','null'],'format':'uuid'},
                                'error':{'type':['string','null']},'created_at':DT,'finished_at':{'type':['string','null'],'format':'date-time'},
                                'feedback':{**feedback,'description':'Only on `/ielts/attempts/{id}` once done. Issue offsets point into `essay`.'},
                                'question':{**S,'description':'Only on `/ielts/attempts/{id}` once done.'},'essay':{**S,'description':'Only on `/ielts/attempts/{id}` once done.'}},
                               ['id','task','label','status','words','overall','scores','target_band','item_slug','job_id','previous_id','error','created_at','finished_at'])
    config=obj({'available':B,'profile':ref('IeltsProfile'),
                'tasks':arr(obj({'id':task,'label':S,'min_words':I,'minutes':I,'modules':arr(S)},['id','label','min_words','minutes','modules'])),
                'skills':{'type':'object'},'targets':arr({'enum':TARGETS}),'exam_windows':arr({'enum':windows}),'feedback_languages':arr(language),
                'limits':obj({'essay_min_words':I,'essay_max_words':I,'read_files':I,'read_pages':I,'reads_per_day':I},['essay_min_words','essay_max_words','read_files','read_pages','reads_per_day'])},['available'])
    endpoint('/ielts/config','get','getIeltsConfig',config,description='Whether IELTS is shown to this account (Admin → IELTS bank, with beta tools on). When `available` is false nothing else is returned and every other `/ielts` route is refused: draw no IELTS entry.')
    endpoint('/ielts/profile','get','getIeltsProfile',ref('IeltsProfile'),description=gate)
    endpoint('/ielts/profile','put','updateIeltsProfile',ref('IeltsProfile'),obj({'module':{'enum':['academic','general','',None]},'target_band':{'type':['string','number','null']},
             'exam_window':{'enum':[*windows,'',None]},'feedback_language':{'enum':['en','uz','ru','',None]},'onboarded':B}),
             description='Sets the fields given; null or empty clears one. `target_band` is one of `/ielts/config` `targets`. `onboarded` true marks the four questions answered or skipped. '+gate)
    endpoint('/ielts/library','get','listIeltsLibrary',obj({'items':arr(ref('IeltsItem')),'page':I,'more':B},['items','page','more']),description='Published practice items, newest first, 20 a page. Listing them counts nothing; each PDF taken is one of the week\'s file tasks. '+gate)
    paths['/ielts/library']['get']['parameters']=[{'name':'skill','in':'query','schema':{'enum':list(SKILLS)}},{'name':'kind','in':'query','schema':{'enum':list(KINDS)}},
        {'name':'module','in':'query','schema':{'enum':['academic','general']},'description':'Items for this module and for both.'},{'name':'topic','in':'query','schema':S},
        {'name':'page','in':'query','schema':{'type':'integer','minimum':1,'default':1}}]
    endpoint('/ielts/library/{slug}','get','getIeltsItem',ref('IeltsItem'),description=gate)
    paths['/ielts/library/{slug}']['get']['parameters']=[{'name':'slug','in':'path','required':True,'schema':S}]
    endpoint('/ielts/library/{slug}/{part}','get','downloadIeltsItem',S,description='`sheet`: the practice PDF; `key`: the answers or model answers (when `has_key`); `picture`: a chart task\'s chart as PNG (when `has_picture`). With the session, a PDF is one of the week\'s file tasks, once a week for each file (`weekly_file_limit`, 429, when none are left); with a `link`, it was counted when the link was made. A picture counts nothing. '+gate)
    paths['/ielts/library/{slug}/{part}']['get']['parameters']=[{'name':'slug','in':'path','required':True,'schema':S},{'name':'part','in':'path','required':True,'schema':{'enum':['sheet','key','picture']}}]
    paths['/ielts/library/{slug}/{part}']['get']['responses']['200']={'description':'A PDF (attachment) or a PNG','content':{'application/pdf':{'schema':{'type':'string','format':'binary'}},'image/png':{'schema':{'type':'string','format':'binary'}}}}
    paths['/ielts/library/{slug}/{part}']['get']['parameters'].append({'name':'link','in':'query','schema':S,'description':'A link from `POST /ielts/library/{slug}/{part}/link`, in place of the session.'})
    endpoint('/ielts/library/{slug}/{part}/link','post','createIeltsItemLink',obj({'url':{**S,'description':'`/api/v1/ielts/library/{slug}/{part}?link=…`, which needs no session.'},'name':S,'expires_in':{**I,'description':'Seconds the link works for.'}},['url','name','expires_in']),obj({}),
        description='Counts the PDF as one of the week\'s file tasks, once a week for each file (`weekly_file_limit`, 429, when none are left); the link\'s own fetch counts nothing more. A link for Telegram to fetch an item\'s file itself (the Mini App\'s WebApp.downloadFile), without the session cookie. It serves this one file for this account for `expires_in` seconds, and stops when the account signs out everywhere. '+gate)
    paths['/ielts/library/{slug}/{part}/link']['post']['parameters']+=[{'name':'slug','in':'path','required':True,'schema':S},{'name':'part','in':'path','required':True,'schema':{'enum':['sheet','key','picture']}}]
    endpoint('/ielts/questions/random','get','randomIeltsQuestion',ref('IeltsItem'),description='A published question for `task` the student has not checked an essay on, or any when all are used; `not_found` (404) with none. '+gate)
    paths['/ielts/questions/random']['get']['parameters']=[{'name':'task','in':'query','schema':{**task,'default':'task2'}},
        {'name':'exclude','in':'query','schema':S,'description':'Slugs just shown, comma-separated (20 at most): another question is given while there is one.'}]
    endpoint('/ielts/essay-reads','post','createIeltsEssayRead',ref('IeltsEssayRead'),obj({'input_ids':{**arr(UUID),'minItems':1,'maxItems':4,'description':'Files uploaded with `purpose` `ielts_essay`: photos and scans together (up to 4 pages), or one Word or text file.'},
             'purpose':{'enum':['essay','question'],'default':'essay'}},['input_ids']),code='201',
             description='Reads the writing in photos, a scan or a file, in a queue the accounts take turns in; ask `GET /ielts/essay-reads/{id}` every two seconds until `done` or `failed`. Free, 10 a day per account (`ielts_read_limit`, 429). Refused with `ielts_read_mixed` (a typed file with others), `ielts_read_pages` (413) or `unsupported_file`. '+gate)
    endpoint('/ielts/essay-reads/{id}','get','getIeltsEssayRead',ref('IeltsEssayRead'),description=gate)
    endpoint('/ielts/writing/quote','post','quoteIeltsWritingCheck',{'allOf':[ref('Quote'),obj({'attempt_id':UUID,'words':I,'min_words':I,'warnings':arr({'enum':['under_length']})},['attempt_id','words','min_words','warnings'])]},
             obj({'task':task,'item_slug':{**S,'description':'A published library item of this task\'s kind: its question is used.'},
                  'question_text':{'type':'string','minLength':20,'maxLength':2000,'description':'The question, typed. Used when no `item_slug` or `question_read_id` is given.'},
                  'question_read_id':{**UUID,'description':'A done read with `purpose` `question`.'},
                  'essay_text':{'type':'string','maxLength':9000,'description':'The essay as typed, or as read and corrected by the student. Wins over `read_id`.'},
                  'read_id':{**UUID,'description':'A done read with `purpose` `essay`, used as read.'},
                  'target_band':{'type':['string','number','null'],'description':'Defaults to the profile\'s.'},'feedback_language':{'enum':['en','uz','ru']},
                  'previous_attempt_id':{**UUID,'description':'A done check of the same task this one rewrites: the report says what changed.'}},['task']),code='201',
             description='Quotes an essay check (`ielts.writing_check`), one of the week\'s AI documents; run it with `POST /jobs` and the quote id, and the job\'s file is the report PDF. Refused before anything is counted with `ielts_essay_too_short` (fewer than 50 words), `ielts_essay_too_long`, `ielts_essay_not_english`, `ielts_question_required`, `ielts_essay_required`, `ielts_reading` (the read is not done) or `weekly_ai_limit`. `under_length` warns of an essay under the task\'s words, whose task band is lowered. '+gate)
    endpoint('/ielts/attempts','get','listIeltsAttempts',obj({'attempts':arr(ref('IeltsAttempt')),'page':I,'more':B},['attempts','page','more']),description='The student\'s checks, newest first, bands only. '+gate)
    paths['/ielts/attempts']['get']['parameters']=[{'name':'page','in':'query','schema':{'type':'integer','minimum':1,'default':1}}]
    endpoint('/ielts/attempts','delete','deleteIeltsHistory',obj({'deleted':I},['deleted']),description='Deletes every check and read of the account (a check being scored finishes first). Report files already made stay until they expire. '+gate)
    endpoint('/ielts/attempts/{id}','get','getIeltsAttempt',ref('IeltsAttempt'),description='One check; once `done`, with its feedback, question and essay. '+gate)
    endpoint('/ielts/attempts/{id}','delete','deleteIeltsAttempt',obj({'deleted':I},['deleted']),description='Refused with `ielts_attempt_busy` (409) while it is being scored. '+gate)
    # Mock exams (apps/ielts/mocks.py): a Reading paper of three bank sets and a Writing paper, each under its own clock.
    from apps.ielts.kinds import QUESTION_TYPES
    nullable_dt={'type':['string','null'],'format':'date-time'}
    option=obj({'label':S,'text':S},['label','text'])
    section=obj({'state':{'enum':['waiting','ready','open','done','not_taken'],'description':'`ready`: it can be opened now (its clock starts then); `waiting`: Reading comes first; `open`: its clock is running; `done`: handed in or out of time; `not_taken`: never opened before the mock ended.'},
                 'minutes':I,'started_at':nullable_dt,'deadline':{**nullable_dt,'description':'Answers are taken until two minutes after it.'},'done_at':nullable_dt},
                ['state','minutes','started_at','deadline','done_at'])
    group=obj({'type':{'enum':list(QUESTION_TYPES)},'instructions':S,'word_limit':{**I,'description':'Most words a written answer may have; 0 for answers picked from options.'},
               'options':{**arr(option),'description':'A headings group\'s list of headings (i, ii, …); empty otherwise.'},'first':I,'last':I,
               'questions':arr(obj({'number':{**I,'description':'Numbered on through the paper.'},'text':S,'options':{**arr(option),'description':'A multiple-choice question\'s options (A–D); empty otherwise.'}},['number','text','options']))},
              ['type','instructions','word_limit','options','first','last','questions'])
    passage=obj({'part':I,'title':S,'paragraphs':arr(obj({'label':S,'text':S},['label','text'])),'groups':arr(group)},['part','title','paragraphs','groups'])
    mock_task=obj({'key':{'enum':['task1','task2']},'task':task,'label':S,'question':S,'min_words':I,'minutes':{**I,'description':'The time the test suggests for this task; the paper\'s clock covers both.'},
                   'item_slug':{**S,'description':'The bank item: its chart is `GET /ielts/library/{slug}/picture` when `has_picture`.'},'has_picture':B,
                   'picture_text':{**S,'description':'The chart\'s data written out, for the picture\'s `alt`: it is not on the paper. Empty when there is no picture.'}},
                  ['key','task','label','question','min_words','minutes','item_slug','has_picture','picture_text'])
    reviewed=obj({'number':I,'passage':I,'type':{'enum':list(QUESTION_TYPES)},'text':S,'given':S,'right':B,'key':{**S,'description':'The answer, then other forms accepted in brackets.'},'explanation':S},
                 ['number','passage','type','text','given','right','key','explanation'])
    marked_task=obj({'key':{'enum':['task1','task2']},'task':task,'label':S,'words':I,'overall':{**S,'description':'`0.0` when nothing was written, `1.0` under 50 words.'},
                     'scores':{'type':'object','description':'Whole bands by criterion, empty when too short to mark.'},'question':S,'essay':S,
                     'feedback':{'anyOf':[feedback,{'type':'null'}],'description':'As an essay check gives it; null when too short to mark.'}},
                    ['key','task','label','words','overall','scores','question','essay','feedback'])
    mock_result=obj({'reading':{'anyOf':[obj({'raw':I,'total':I,'band':S,'by_type':arr(obj({'type':{'enum':list(QUESTION_TYPES)},'right':I,'total':I},['type','right','total'])),'review':arr(reviewed)},['raw','total','band','by_type','review']),{'type':'null'}],'description':'Null when Reading was not taken.'},
                     'writing':{'anyOf':[obj({'band':{**S,'description':'(Task 1 + 2 × Task 2) / 3, rounded to the half band.'},'tasks':arr(marked_task)},['band','tasks']),{'type':'null'}],'description':'Null when Writing was not taken.'}},[])
    summary_fields={'id':UUID,'module':{'enum':['academic','general']},'status':{'enum':['reading','writing','scoring','done','failed']},'created_at':DT,'finished_at':nullable_dt,
                    'reading_band':band,'writing_band':band,'job_id':{'type':['string','null'],'format':'uuid','description':'The marking job: its file is the result PDF.'}}
    summary_required=['id','module','status','created_at','finished_at','reading_band','writing_band','job_id']
    models['IeltsMockSummary']=obj(summary_fields,summary_required)
    models['IeltsMock']=obj({**summary_fields,'now':{**DT,'description':'The server\'s time: count the clock down from it, not from the device\'s.'},'expires_at':{**DT,'description':'The mock is marked with what was saved once its day ends.'},
                             'error':{'type':['string','null']},'questions':{**I,'description':'Questions in the Reading paper (39–42; the band is read at 40).'},
                             'sections':obj({'reading':section,'writing':section},['reading','writing']),
                             'reading':{'anyOf':[obj({'passages':arr(passage),'answers':{'type':'object','description':'Saved answers by question number.'}},['passages','answers']),{'type':'null'}],'description':'While Reading is open: the paper, never its answers.'},
                             'writing':{'anyOf':[obj({'tasks':arr(mock_task),'answers':{'type':'object','description':'Saved essays: `task1`, `task2`.'}},['tasks','answers']),{'type':'null'}],'description':'While Writing is open.'},
                             'result':{'anyOf':[mock_result,{'type':'null'}],'description':'Once done.'}},
                            [*summary_required,'now','expires_at','error','questions','sections','reading','writing','result'])
    endpoint('/ielts/mocks','get','listIeltsMocks',obj({'mocks':arr(ref('IeltsMockSummary')),'open':{'anyOf':[ref('IeltsMockSummary'),{'type':'null'}],'description':'The mock being taken.'},
                                                         'ready':obj({'academic':B,'general':B},['academic','general']),
                                                         'week':{**obj({'limit':{'type':['integer','null']},'used':I,'remaining':{'type':['integer','null']}},['limit','used','remaining']),'description':'This week\'s AI documents: a mock takes one when it starts.'},
                                                         'sections':arr(obj({'id':{'enum':['reading','writing']},'minutes':I},['id','minutes']))},['mocks','open','ready','week','sections']),
             description='The student\'s mocks, newest first, and whether a whole mock can be made for each module. '+gate)
    endpoint('/ielts/mocks','post','startIeltsMock',ref('IeltsMock'),obj({'module':{'enum':['academic','general','']}}),code='201',
             description='Starts a mock (201), which takes one of the week\'s AI documents now; with one being taken, returns that one (200) and takes nothing. `module` defaults to the profile\'s. Refused with `ielts_module_required`, `ielts_mock_unavailable` (409, the bank cannot make one), `weekly_ai_limit` (429) or `channels_required`. Send `X-Client-Channel: mini_app` from inside Telegram so the result also comes to the chat. '+gate)
    paths['/ielts/mocks']['post']['responses']['200']={'description':'The mock already being taken','content':{'application/json':{'schema':ref('IeltsMock')}}}
    endpoint('/ielts/mocks/{id}','get','getIeltsMock',ref('IeltsMock'),description='One mock as time has left it: a section past its deadline is closed, and a mock whose time is up is handed to marking. '+gate)
    endpoint('/ielts/mocks/{id}','delete','deleteIeltsMock',obj({'deleted':I},['deleted']),description='Refused with `ielts_mock_busy` (409) while it is taken or marked. '+gate)
    endpoint('/ielts/mocks/{id}/again','post','markIeltsMockAgain',ref('IeltsMock'),obj({}),description='Marks a `failed` mock once more: one of the week\'s AI documents again. Refused with `ielts_mock_closed` (409) for any other mock, or `weekly_ai_limit`. '+gate)
    for name in ('reading','writing'):
        title=name.title()
        endpoint(f'/ielts/mocks/{{id}}/{name}/start','post',f'startIeltsMock{title}',ref('IeltsMock'),obj({}),
                 description=f'Opens {title} and starts its clock (opening it again changes nothing). Refused with `ielts_mock_closed` (409) when it cannot be opened: '+('it is over.' if name=='reading' else 'Reading is not handed in yet, or it is over.')+' '+gate)
        given=({'type':'object','additionalProperties':{'type':['string','null'],'maxLength':200},'description':'Answers by question number (as a string); merged over those saved.'} if name=='reading'
               else obj({'task1':{'type':['string','null']},'task2':{'type':['string','null']}},[]))
        endpoint(f'/ielts/mocks/{{id}}/{name}/answers','put',f'saveIeltsMock{title}',obj({'saved_at':DT,'deadline':nullable_dt},['saved_at','deadline']),obj({'answers':given},['answers']),
                 description='Saves answers as they change. Refused with `ielts_mock_closed` (409) after the deadline and its two minutes; what was saved before stands. '+gate)
        endpoint(f'/ielts/mocks/{{id}}/{name}/submit','post',f'submitIeltsMock{title}',ref('IeltsMock'),obj({'answers':given}),
                 description='Saves these answers and hands the section in: '+('Writing can then be opened.' if name=='reading' else 'the mock is marked; its job\'s file is the result PDF, and `result` is filled once done.')+' Refused with `ielts_mock_closed` (409) when it is over. '+gate)

def extend_schema(models, endpoint, paths):
    """Public studio and commerce schemas; staff configuration stays excluded."""
    from operations.integrations import EDITOR_FLAGS
    O={'type':'object'}
    SLIDE_FIELDS=_slide_fields()
    nullable_string={'type':['string','null']}
    version=obj({'version':I},['version'])
    deleted=obj({'deleted':B},['deleted'])
    models.update({
        # Slides also carry the layout they chose and what fills it. Optional:
        # a document section never has them, and an older deck has `auto`.
        'GenerationSection':obj({'id':S,'heading':S,'body':S,'notes':S,**SLIDE_FIELDS},['id','heading','body']),
        'GenerationQuestion':obj({'id':S,'stem':S,'options':arr(S),'answer':S,'explanation':S,'topic':S,'marks':I},['id','stem','answer','marks']),
        'GenerationContent':obj({'title':S,'sections':arr(ref('GenerationSection')),'questions':arr(ref('GenerationQuestion')),'citations':arr(obj({'asset_id':UUID,'page':I}))},['title','sections','questions']),
        'GenerationDraft':obj({'id':UUID,'feature_id':S,'version':I,'provider_mode':S,'expires_at':KEPT_DT,'title':S,'prompt':S,'source_text':S,'source_ids':arr(UUID),'excerpts':arr(obj({'asset_id':UUID,'page':I,'text':S})),'cv_unread':{**arr(obj({'asset_id':UUID,'pages':I,'whole':B},['asset_id','pages'])),'description':'A CV made from files (`ai.cv`): each file not read whole, with how many of its pages were left out; `whole` when none of it was read. Absent when everything was read.'},'cv_facts':{**obj({'given':arr(S),'missing':arr(S),'optional_missing':arr(S)},['given','missing','optional_missing']),'description':'A new CV (`ai.cv`): which of its facts the description and files give. `given` lists the facts found, `missing` the required ones not found (`name`, `contact`, `background`) and `optional_missing` the optional ones not found, each in the order of the feature\'s `cv_facts`. A draft made after the customer insisted can still have `missing` facts. Absent on a change.'},'output_locale':{'enum':['en','uz','ru']},'output_format':{'enum':['pdf','pptx']},'options':O,'content':ref('GenerationContent'),'outline':arr(obj({'id':S,'title':S,'body':S}))},['id','feature_id','version','provider_mode','expires_at','title','output_locale','output_format','content']),
        'SavedDefinition':obj({'id':UUID,'name':S,'kind':{'enum':['workflow','template','form']},'version':I,'content':O,'output_locale':S,'steps':arr(ref('WorkflowStep'))},['id','name','kind','version']),
        'WorkflowStep':obj({'feature_id':S,'parameters':O},['feature_id']),
        'WorkflowQuote':obj({'workflow_id':UUID,'version':I,'input_ids':arr(UUID),'steps':arr(ref('WorkflowStep')),'confirmation_required':B,'confirmation_token':S,'expires_at':DT,'limitations':arr(S)},['workflow_id','version','input_ids','steps','confirmation_required','confirmation_token','expires_at','limitations']),
        'WorkflowRun':obj({'id':UUID,'status':S,'jobs':arr(ref('Job'))},['id','status','jobs']),
        'PracticeResult':obj({'score':I,'max_score':I,'questions':arr(obj({'question_id':S,'correct':B,'expected_answer':S,'explanation':S,'marks':I})),'weak_topics':arr(S),'grading':S},['score','max_score','questions','weak_topics','grading']),
        'EducationProject':obj({'id':UUID,'title':S,'version':I,'expires_at':DT,'created_at':DT,'attempts':arr(ref('PracticeResult')),'content':ref('GenerationContent')},['id','title','version','expires_at','attempts']),
        'ShareGrant':obj({'id':UUID,'artifact_id':UUID,'url':S,'expires_at':DT,'revoked':B},['id','expires_at']),
        'EditorDocument':obj({'id':UUID,'version':I,'file':{**ref('Asset'),'description':'The file the draft is on, as the editor opens it. One kept as the source of an AI document is opened for its own day only, as any file is (24 hours, or to the end of the latest task it went into): `expires_at` is when that day ends, and after it the file is `expired` and left out of the list, though it is still stored for changing that document.'},'pages':arr(obj({'width':{'type':'number'},'height':{'type':'number'}},['width','height'])),'form_fields':arr(obj({'name':S,'type':S},['name','type'])),'image_counts':arr(I),'commands':arr(ref('EditorCommand')),'input_ids':arr(UUID),'limits':{**obj({'commands':I,'bytes':I},['commands','bytes']),'description':'The most a draft holds: `commands` changes, measuring `bytes` as UTF-8 compact JSON with the defaults filled in, the count of `new TextEncoder().encode(JSON.stringify(commands)).length`.'},'updated_at':{'type':['string','null'],'format':'date-time','description':'When the draft last changed; null until it first does.'},'device':{'type':'string','maxLength':40,'description':'The device that last changed it, as it named itself; empty when it did not.'}},['id','version','file','pages','commands','input_ids','limits','updated_at','device']),
        'Payment':obj({'id':UUID,'invoice_id':UUID,'kind':S,'plan':nullable_string,'term':{'enum':['month','year']},'amount':I,'currency':S,'sandbox':B,'occurred_at':DT,'is_renewal':B,'refunded':I,'status':S,'refund_status':nullable_string,'provider':S},['id','invoice_id','kind','amount','currency','sandbox','occurred_at','is_renewal','refunded','status']),
        'Subscription':obj({'id':UUID,'plan':S,'status':S,'renewal_enabled':B,'current_period_end':DT,'active_until':{'type':['string','null'],'format':'date-time'},'scheduled_plan':nullable_string,'scheduled_at':{'type':['string','null'],'format':'date-time'},'requires_new_checkout':B,'sandbox':B,'provider':S},['id','plan','status','renewal_enabled','current_period_end','sandbox']),
        'ManualPayment':obj({'id':UUID,'reference':S,'plan':{'enum':['plus','premium']},'term':{'enum':['month','year']},'amount':I,'currency':S,'status':{'enum':['awaiting','submitted','approved','rejected','cancelled','expired','refunded']},'channel':S,'card':obj({'number':nullable_string,'last4':S,'holder':S,'label':S},['number','last4','holder','label']),'receipt_received':B,'payer_note':S,'created_at':DT,'expires_at':DT,'submitted_at':{'type':['string','null'],'format':'date-time'},'decided_at':{'type':['string','null'],'format':'date-time'},'rejection_reason':nullable_string,'starts_at':{'type':['string','null'],'format':'date-time'},'active_until':{'type':['string','null'],'format':'date-time'}},['id','reference','plan','amount','currency','status','card','receipt_received','created_at','expires_at']),
        # `price` is what the customer sends today; `regular_price` is the plan's
        # price before any discount, and `discount` the one running, if any.
        'ManualPaymentOptions':obj({'enabled':B,'currency':S,'period_days':I,'plans':arr(obj({'plan':{'enum':['plus','premium']},'price':I,'regular_price':I,'discount':{'anyOf':[ref('PlanDiscount'),{'type':'null'}]},'yearly':{'anyOf':[ref('PlanYearly'),{'type':'null'}]}},['plan','price','regular_price','discount'])),'automatic':obj({'available':{**B,'description':'Whether this customer may pay online through inPAY now.'},'provider':{'const':'inpay'},'test':{**B,'description':'The owner trying it with a test key: no money moves and no plan is granted.'}},['available']),'payment':{'anyOf':[ref('ManualPayment'),{'type':'null'}]},'checkout':{'anyOf':[ref('Checkout'),{'type':'null'}],'description':'This customer\'s automatic payment worth showing: the open one, or one decided in the last week.'}},['enabled','currency','period_days','plans','automatic','payment','checkout']),
        # An automatic payment through inPAY. `checkout_url` is given only to the signed-in customer who started it, while it can be paid.
        'Checkout':obj({'id':UUID,'plan':{'enum':['plus','premium']},'term':{'enum':['month','year']},'amount':I,'currency':S,'status':{'enum':['pending','paid','failed','cancelled','expired','refunded']},'test':B,'channel':{'enum':['web','bot']},'checkout_url':nullable_string,'bot_url':nullable_string,'created_at':DT,'expires_at':DT,'paid_at':{'type':['string','null'],'format':'date-time'},'starts_at':{'type':['string','null'],'format':'date-time'},'active_until':{'type':['string','null'],'format':'date-time'},'receipt_url':nullable_string},['id','plan','amount','currency','status','test','channel','checkout_url','bot_url','created_at','expires_at','paid_at','starts_at','active_until','receipt_url']),
        'AutoRenewalState':obj({'offered':{**B,'description':'Whether this customer may save a card on the website and renew monthly now.'},
                                'card':{'anyOf':[obj({'id':UUID,'masked':S,'last4':S,'expiry':S,'consent_max':{'type':['integer','null']},
                                                      'here':{**B,'description':'Saved on the website: only such a card is charged in one tap here. A card saved in the bot renews, but is paid with in one tap in the bot.'}},
                                                     ['id','masked','last4','expiry','consent_max','here']),{'type':'null'}]},
                                'renewal':{'anyOf':[obj({'status':{'enum':['on','off','stopped']},'plan':S,'renews_at':DT,'amount':{'type':['integer','null']},'attempts':I,
                                                         'next_try_at':{'type':['string','null'],'format':'date-time'},'stopped_reason':S,'card_last4':S},
                                                        ['status','plan','renews_at','amount','attempts','next_try_at','stopped_reason','card_last4']),{'type':'null'}]},
                                'can_turn_on':{**B,'description':'Renewal is off and can be turned on again from the saved card, for the plan paid now.'}},
                               ['offered','card','renewal','can_turn_on']),
        # One charge of a saved card. `pending` while inPAY's answer is awaited; `reason` says why a failed one failed.
        'CardCharge':obj({'id':UUID,'status':{'enum':['pending','paid','failed','review','refunded']},'plan':{'enum':['plus','premium']},'amount':I,'currency':S,'last4':S,
                          'reason':{'type':['string','null'],'enum':['declined','consent_limit','card_removed','unavailable',None]},
                          'active_until':{'type':['string','null'],'format':'date-time'},
                          'renews_at':{'type':['string','null'],'format':'date-time','description':'When renewal next charges this card, for a first month that turned it on.'}},
                         ['id','status','plan','amount','currency','last4','reason','active_until','renews_at']),
        # A card being saved: `binding` while the code inPAY texted to `phone` is awaited, then `active`, or `expired`/`removed`.
        'SavedCardState':obj({'id':UUID,'status':{'enum':['binding','active','expired','removing','removed']},'plan':{'type':['string','null'],'enum':['plus','premium',None]},
                              'last4':S,'bind_url':{**nullable_string,'description':'Always null since cards are saved in DocMaster\'s own form (API v2).'},
                              'phone':{**S,'description':'Where the code went, masked by inPAY ("99890*****67"); empty once the card is no longer waiting for it.'},
                              'code_expires_at':{'type':['string','null'],'format':'date-time','description':'When the code stops being accepted, while `binding`.'},
                              'resend_in':{'type':['integer','null'],'description':'Seconds until another code may be asked for; only in the answer that sent one.'},
                              'charge':{'anyOf':[ref('CardCharge'),{'type':'null'}]}},
                             ['id','status','plan','last4','bind_url','phone','code_expires_at','resend_in','charge']),
        'SubscriptionState':obj({'plan':S,'subscription':{'anyOf':[ref('Subscription'),{'type':'null'}]},'sandbox':B},['plan','subscription','sandbox']),
        'BotDelivery':obj({'id':UUID,'status':S,'attempts':I},['id','status','attempts']),
        'DeckPins':obj({'design':S,'deck_seed':S,'body_size':{'type':'number'},'variants':{'type':'object','additionalProperties':S},
                        'photos':{'type':'object','additionalProperties':obj({'asset_id':{'type':['string','null'],'format':'uuid'},'candidates':arr(obj({'asset_id':UUID},['asset_id'])),
                                                                               'offered':{**I,'description':'Every candidate on offer, those with no stored copy too: what Another picture can reach.'}},['asset_id','candidates'])}},
                       ['design','deck_seed','body_size','variants','photos']),
    })
    models['GenerationMaterial']=obj({'key':S,'title':S,'sections':arr(ref('GenerationSection')),'questions':arr(ref('GenerationQuestion')),'citations':arr(obj({'asset_id':UUID,'page':I,'quote':S}))},['key','title','sections','questions'])
    models['GenerationContent']['properties']['materials']=arr(ref('GenerationMaterial'))
    models['GenerationContent']['properties']['citations']['items']['properties']['quote']=S
    for field in ('transcription_ready','transcription_reviewed'):models['GenerationDraft']['properties'][field]={'type':'boolean','readOnly':True}
    models['GenerationDraft']['properties']['revision']=obj({'source_draft_id':UUID,'source_version':I,'selected_section_ids':arr(S),'base_content':ref('GenerationContent')})
    models['DeckPictures']=obj({'on':{**B,'description':'Whether the slide editor may change pictures at all (the `photos_task` switch).'},'stock':{**B,'description':'Whether pictures can come from the photo library now: Add to all slides and Find more need it.'},
                                'per_deck':{**I,'description':'Pictures this deck may hold.'},'pinned':{**I,'description':'Slides that wear one now.'},
                                'fills_left':{**I,'description':'Add to all slides left today (Tashkent).'},'searches_left':{**I,'description':'Find more left today.'},
                                'style':{'enum':['photo','illustration']}},['on','stock','per_deck','pinned','fills_left','searches_left','style'])
    models['GenerationDraft']['properties']['send']={**obj({'counted_this_week':B},['counted_this_week']),'readOnly':True,'description':'A drawn deck read in the slide editor (GET, PATCH and the picture and design calls): whether a send of it this week uses no file task, as it was counted already.'}
    models['GenerationDraft']['properties']['pictures']={**ref('DeckPictures'),'readOnly':True,'description':'A drawn deck opened in the slide editor: what its Pictures sheet allows now.'}
    models['GenerationDraft']['properties']['render']={**ref('DeckPins'),'readOnly':True,'description':'A generated deck (`ai.pptx`): how it was drawn, so an edit changes only the slide it touches. `variants` and `photos` are by section id; a photo `asset_id` is the account\'s own file, null when none was kept, and `candidates` are small copies kept on offer for that slide, possibly none. `deck_seed` is opaque. Absent until a deck has been made.'}
    # Typed command alternatives exactly match the processor's strict allowlist.
    from processors.editor import FIELDS
    # What a field is, past a plain string. `original` and `text` carry the bound normalize holds them to.
    TYPED={'angle':{'type':'integer','enum':[90,180,270]},'order':{'type':'array','minItems':1,'items':{'type':'integer','minimum':1}},
           'bold':B,'italic':B,'font':{'enum':['sans','serif']},'color':{'type':'string','pattern':'^#[0-9A-Fa-f]{6}$'},
           'text':{'type':'string','maxLength':2000},'original':{'type':'string','minLength':1,'maxLength':2000}}
    OPTIONAL={'font_size','color','stroke_width','font','bold','italic'}
    commands=[]
    for kind,fields in FIELDS.items():
        fieldspec={name:TYPED.get(name,S) for name in fields}
        fieldspec['type']={'const':kind}
        for name in ('page','input_index','image_index'):
            if name in fields:fieldspec[name]={'type':'integer','minimum':0 if name=='image_index' else 1}
        for name in ('x','y','width','height','font_size','stroke_width'):
            if name in fields:fieldspec[name]={'type':'number','minimum':0}
        if 'points' in fields:fieldspec['points']={'type':'array','minItems':2,'maxItems':200,'items':{'type':'array','minItems':2,'maxItems':2,'items':{'type':'number','minimum':0}}}
        command=obj(fieldspec,sorted(fields-OPTIONAL-({'text'} if kind=='redact' else set())));command['additionalProperties']=False;commands.append(command)
    models['EditorCommand']={'oneOf':commands,'description':'PDF points from displayed top-left, pages start at 1, image indices start at 0. Image input indices reference extra uploaded assets. Redaction requires explicit rasterization acknowledgement and a separate export. Every position is in source page numbers: `reorder.order` lists all source pages, deleted ones too, and the final order is that minus the deleted pages.'}
    studio_feature=obj({'id':S,'name':S,'surface':S,'eligible':B,'requires_provider':B,'parameter_schema':O,'locales':arr(S),'cv_facts':{**obj({'required':arr(S),'optional':arr(S)},['required','optional']),'description':'Only for `ai.cv`: the facts a CV is made of, in the order they are shown. A new CV is refused with `cv_missing` (400; `message_params.missing` and `optional_missing` list the facts) while a `required` one is missing from what the customer gave and wrote, unless they insist (`options.topic_given`).'}},['id','name','eligible'])
    template=obj({'id':S,'name':S,'locales':arr(S),'kind':S,'style':O,'eligible':B},['id','name'])
    models['BatchQuote']=obj({'id':UUID,'quote_id':UUID,'feature_id':S,'groups':arr(obj({'index':I,'feature_id':S,'input_ids':arr(UUID),'normalized_parameters':O})),'affordable':B,'expires_at':DT,'max_children':I,'reservation_mode':S,'template':obj({'id':UUID,'name':S,'version':I},['id','name','version']),'limitations':arr(S)},['id','quote_id','feature_id','groups','affordable','expires_at','reservation_mode','limitations'])
    models['BatchRun']=obj({'id':UUID,'quote_id':UUID,'feature_id':S,'status':S,'created_at':DT,'completed_at':{'type':['string','null'],'format':'date-time'},'children':arr(obj({'index':I,'feature_id':S,'status':S,'job':{'anyOf':[ref('Job'),{'type':'null'}]},'error':{'anyOf':[ref('Error'),{'type':'null'}]}})),'jobs':arr(ref('Job')),'counts':{'type':'object','additionalProperties':I}},['id','quote_id','feature_id','status','children','jobs','counts'])
    endpoint('/health','get','getHealth',obj({'status':S,'service':S,'api_version':S},['status','service','api_version']),public=True)
    endpoint('/batches/quotes','post','quoteBatch',ref('BatchQuote'),{'oneOf':[obj({'feature_id':{'enum':['batch.convert','batch.compress','batch.image_sets']},'groups':arr(obj({'feature_id':S,'input_ids':arr(UUID),'parameters':O},['input_ids']))},['feature_id','groups']),obj({'feature_id':{'const':'editor.batch_forms'},'template_id':UUID,'template_version':I,'input_ids':arr(UUID)},['feature_id','template_id','template_version','input_ids'])]},code='201')
    endpoint('/batches','get','listBatches',obj({'results':arr(ref('BatchRun'))},['results']))
    endpoint('/batches','post','submitBatch',ref('BatchRun'),obj({'quote_id':UUID},['quote_id']),code='201',description='Child jobs reserve when started and settle separately. Successful children stay charged when other children fail; no parent task charge.')
    endpoint('/batches/{id}','get','getBatch',ref('BatchRun'))
    endpoint('/batches/{id}','post','continueBatch',ref('BatchRun'),obj({}))
    endpoint('/batches/{id}/resume','post','resumeBatch',ref('BatchRun'),obj({}))
    endpoint('/batches/{id}/resume','get','getBatchResumeStatus',ref('BatchRun'))
    endpoint('/studio/config','get','getStudioConfig',obj({'provider':obj({'id':S,'mode':S,'label':S,'configured':B},['id','mode','label','configured']),'features':arr(studio_feature),'generation_features':arr(studio_feature),'templates':arr(template),'limits':{**O,'properties':{'editor':{**obj({name:B for name in EDITOR_FLAGS},EDITOR_FLAGS),'description':'Which parts of the new editors are on. The web treats a missing one as off.'}}}},['provider','features','generation_features','templates','limits']))
    create=obj({'feature_id':S,'title':S,'prompt':S,'source_text':S,'source_ids':arr(UUID),'output_locale':{'enum':['en','uz','ru']},'output_format':{'enum':['pdf','pptx']},'options':O},['feature_id'])
    endpoint('/generation/drafts','get','listGenerationDrafts',obj({'results':arr(ref('GenerationDraft'))},['results']))
    endpoint('/generation/drafts','post','createGenerationDraft',ref('GenerationDraft'),create,code='201',description='Uncharged encrypted authoring draft. Local authoring is not an AI response. Provider generation happens only after a confirmed quote.')
    endpoint('/generation/drafts/{id}','get','getGenerationDraft',ref('GenerationDraft'))
    endpoint('/generation/drafts/{id}','patch','updateGenerationDraft',ref('GenerationDraft'),obj({'version':I,'title':S,'prompt':S,'source_text':S,'source_ids':arr(UUID),'output_locale':{'enum':['en','uz','ru']},'output_format':{'enum':['pdf','pptx']},'options':O,'content':ref('GenerationContent'),'outline':arr(obj({'id':S,'title':S,'body':S,'notes':S,**SLIDE_FIELDS}))},['version']))
    endpoint('/generation/drafts/{id}','delete','deleteGenerationDraft',deleted)
    endpoint('/generation/drafts/{id}/outline','post','reviewGenerationOutline',ref('GenerationDraft'),version)
    deck_design=obj({'id':S,'name':S,'theme':{'enum':['light','dark','bold']},'photo':B,'pattern':S,'composition':S,'preview':S,'heading_font':S,'body_font':S,'colours':{'type':'object','additionalProperties':S}},['id','name','theme','colours'])
    endpoint('/studio/deck-designs','get','listDeckDesigns',obj({'categories':arr(obj({'id':S,'name':S,'designs':arr(deck_design)},['id','name','designs'])),'default_pages':I},['categories','default_pages']),description='Every design a deck can wear, grouped by category, in the colours each renders in. `locale` (en, uz, ru) names the categories.')
    paths['/studio/deck-designs']['get'].setdefault('parameters',[]).append({'name':'locale','in':'query','schema':{'enum':['en','uz','ru']}})
    # The AI PDF and AI Slides category lists of the bot, for the web's picker (apps/studio/categories/catalogue.picker).
    models['StudioCategory']=obj({'id':S,'kind':{'enum':['category','group','other']},'label':{**S,'description':'The bot button\'s words without its emoji.'},
        'hint':{'type':['string','null'],'description':'category and group: the line under the button in a top list; null inside a group.'},
        'prompt':{**arr(S),'description':'category: its own instructions (the bot\'s prompt), one paragraph each, without emoji.'},
        'examples':{**arr(S),'description':'category: one to three descriptions it is made from, as the customer would write them.'},
        'attach':{**B,'description':'category: whether it takes PDF, Word (.docx, .doc) or text files, uploaded with `purpose` `ai_source`.'},
        'children':{**arr(ref('StudioCategory')),'description':'group: its own list, categories and its Boshqa.'}},['id','kind','label'])
    endpoint('/studio/categories','get','listStudioCategories',obj({'features':obj({'ai.pdf_topic':arr(ref('StudioCategory')),'ai.pptx':arr(ref('StudioCategory'))},['ai.pdf_topic','ai.pptx'])},['features']),description='The category lists AI PDF (`ai.pdf_topic`) and AI Slides (`ai.pptx`) open with, as the bot shows them: the categories customers may pick now, a group when something under it may be picked, and Boshqa (`other`, today\'s description without a category). A service\'s list is empty while the owner\'s switch is off or nothing of it is ticked: the service then opens today\'s description. A category picked is `options.category` on `POST /generation/drafts` (a category no longer offered is `category_unavailable`, 409); Boshqa sends none. `locale` (en, uz, ru; the account\'s when left out) is the language of every word.')
    paths['/studio/categories']['get']['parameters']=[{'name':'locale','in':'query','schema':{'enum':['en','uz','ru']}}]
    endpoint('/studio/categories/chosen','post','recordStudioCategoryChosen',obj({'recorded':B},['recorded']),obj({'category':S},['category']),description='A category\'s screen opened: counted as the bot counts a tap on its button, once per account and category in half an hour, for the admin\'s chosen-versus-made. An id the catalogue does not hold is `invalid_parameters`.')
    endpoint('/studio/deck-designs/{design}.png','get','getDeckDesignPreview',S,public=True,description='A design\'s cover as the theme picker shows it, with a sample title in `locale`. Public and immutable: the catalogue\'s `preview` URL carries the design\'s version.')
    paths['/studio/deck-designs/{design}.png']['get']['parameters']=[{'name':'design','in':'path','required':True,'schema':S},{'name':'locale','in':'query','schema':{'enum':['en','uz','ru']}},{'name':'v','in':'query','schema':S}]
    paths['/studio/deck-designs/{design}.png']['get']['responses']['200']={'description':'PNG cover thumbnail','content':{'image/png':{'schema':{'type':'string','format':'binary'}}}}
    from apps.studio.cv.templates import DRAWERS,TONES
    face={'enum':['serif','sans']}
    models['CvTemplate']=obj({'id':S,'name':S,'category':S,'drawer':{'enum':list(DRAWERS)},'photo':B,'tone':{'enum':list(TONES)},'preview':S,'fonts':obj({'heading':face,'body':face},['heading','body']),'colours':obj({role:S for role in ('accent','secondary','tint','ink','fill')},['accent','secondary','tint','ink','fill'])},['id','name','category','drawer','photo','tone','preview','fonts','colours'])
    endpoint('/studio/cv-templates','get','listCvTemplates',obj({'categories':arr(obj({'id':S,'name':S,'templates':arr(ref('CvTemplate'))},['id','name','templates'])),'default':S},['categories','default']),description='Every template a CV can wear, grouped by category, in the colours each renders in. `locale` (en, uz, ru) names the categories; `default` is the template Auto starts from.')
    paths['/studio/cv-templates']['get'].setdefault('parameters',[]).append({'name':'locale','in':'query','schema':{'enum':['en','uz','ru']}})
    endpoint('/studio/cv-templates/{template}.png','get','getCvTemplatePreview',S,public=True,description='A template\'s page 1 with a fictional sample CV in `locale`, 480 px wide. Public and immutable: the catalogue\'s `preview` URL carries the catalogue\'s version.')
    paths['/studio/cv-templates/{template}.png']['get']['parameters']=[{'name':'template','in':'path','required':True,'schema':S},{'name':'locale','in':'query','schema':{'enum':['en','uz','ru']}},{'name':'v','in':'query','schema':S}]
    paths['/studio/cv-templates/{template}.png']['get']['responses']['200']={'description':'PNG page thumbnail','content':{'image/png':{'schema':{'type':'string','format':'binary'}}}}
    endpoint('/studio/cv-reads','get','listCvReads',obj({'reads':arr(ref('CvRead')),'ahead':I,'estimated_seconds':{'type':['integer','null'],'minimum':0}},['reads','ahead','estimated_seconds']),description='How the reading of a CV\'s files stands. A file uploaded with `purpose` `cv_source` is read once, in a queue the accounts take turns in, never while a draft is made: a CV draft (`ai.cv`, `cv_source` `linkedin` or `file`) whose files are still queued or being read is refused with `cv_reading` (409; `message_params.ahead` and `estimated_seconds` as here), to be made again once they are read. `ids` names the account\'s own files, at most ten; an id that is no live file of theirs is `file_unavailable` (404). A file with no read yet is queued. `ahead` is how many reads of other customers\' files finish before the first of these still queued is read (the account\'s own files are not ahead of it): 0 when none waits or one of them is being read; each read\'s own `ahead` counts every read before that file. `estimated_seconds` is about how long until the last is read, counting what is left of the reads in progress: 0 when none waits, null with no recent reads to tell it from or while no reader is taking the queued reads. Asked every two seconds or so while waiting; more than 120 in an account\'s minute (counted from its first request) is `rate_limited`.')
    paths['/studio/cv-reads']['get']['parameters']=[{'name':'ids','in':'query','required':True,'style':'form','explode':True,'schema':{'type':'array','items':UUID,'minItems':1,'maxItems':10}}]
    endpoint('/studio/cv-reads','delete','cancelCvReads',obj({'cancelled':I},['cancelled']),description='Takes files the customer removed from a CV out of the reading queue: their reads still queued are dropped. A read already started finishes; ids that are gone or not the account\'s are passed over. A file dropped here and used after all is queued again when a draft asks for it.')
    paths['/studio/cv-reads']['delete']['parameters']=paths['/studio/cv-reads']['delete'].get('parameters',[])+paths['/studio/cv-reads']['get']['parameters']
    endpoint('/generation/drafts/{id}/setup','post','setupGenerationDraft',obj({'draft':ref('GenerationDraft'),'quote':ref('Quote')},['draft','quote']),obj({'pages':{'type':'integer','minimum':1,'maximum':200},'deck_design':S,'cv_template':S},[]),description='A deck\'s slide count and design, or a CV\'s template, chosen over what its description says. A deck (`ai.pptx`) takes `pages` and `deck_design` (a design id or `auto`); a CV (`ai.cv`) takes `cv_template` (a template id or `auto`); anything else is refused. Returns the new quote; the review in the Telegram chat is redrawn with it.')
    endpoint('/generation/drafts/{id}/designs','post','reviewDeckDesigns',obj({'draft':ref('GenerationDraft'),'index':{**I,'description':'Where the deck\'s own design is in `designs`, from 0.'},'designs':arr(obj({'id':{**S,'description':'A design id, or `auto` for the model\'s choice while writing.'},'name':{**S,'description':'The design\'s name; empty for `auto`.'},'card':{**S,'description':'An absolute address of the design\'s card (its cover over two slides, in the deck\'s language), the picture the bot shows above its review; empty for `auto` or when there is none.'}},['id','name','card']))},['draft','index','designs']),description='The designs a new deck\'s review flips through with Back and Next, in order: the designs picked for it (the model\'s ranking, else its category\'s looks and the general ones), then every other design; past the last it comes round to the first. The first call for a deck asks the model to rank its picks, a few seconds, and saves the draft as a new version: ask the quote after it, of the draft returned. A design is flipped to by saving `options.deck_design` on the draft (`auto` for the model\'s choice). `controls_expired` for a change, `generation_finished` for a deck already made, `invalid_parameters` for anything but `ai.pptx`.')
    endpoint('/generation/drafts/{id}/quote','post','quoteGenerationDraft',ref('Quote'),obj({'version':I,'stage':{'enum':['document','outline']}},['version']),code='201')
    models.update({
        'DeckExportSummary':obj({'slides':I,'format':{'enum':['pptx','pdf','both']},'kept_until':{**DT,'description':'When a file made now would expire.'},'size_estimate':{**I,'description':'About how many bytes the files come to.'},'cost':ref('QuoteCost'),
                                 'warnings':{**arr(S),'description':'What the file would come without: `logo_left_out` when the logo is no longer stored.'}},['slides','format','kept_until','size_estimate','cost','warnings']),
        'DeckSlideFit':obj({'id':S,'index':{**I,'description':'The slide\'s position in the deck, from 0.'},'fits':B,'words_over':{**I,'description':'Words of this slide that would not show.'},
                            'lines_used':{**I,'description':'Lines its text takes at the sizes it is set in. Past `lines_max` whenever it does not fit.'},'lines_max':I,
                            'layouts_fitting':{**arr({'type':'string','enum':_slide_fields()['layout']['enum'][1:]}),'description':'The layouts that can carry this slide and show all of it.'}},
                           ['id','index','fits','words_over','lines_used','lines_max','layouts_fitting']),
    })
    endpoint('/generation/drafts/{id}/export-quote','post','quoteDeckExport',{'allOf':[ref('Quote'),obj({'summary':ref('DeckExportSummary')},['summary'])]},
             obj({'version':I,'format':{'enum':['pptx','pdf','both']},'deliver':{'enum':['chat','download']}},['version','format','deliver']),code='201',
             description='The price of sending a generated deck again from its draft, as PowerPoint, PDF or both: no AI edit, one file task, submitted through `/jobs`. It holds nothing of the deck but ids and the format. Refused, with status 409, when: `version_conflict`; `generation_running`; `deck_not_editable` (not a deck, or none has been drawn from this draft yet); `pinned_asset_expired` (`message_params.sections`: [{id, index}], the slides whose picture is no longer stored); `slide_text_too_long` (`message_params.sections`: [{id, index, words_over}], the slides whose text would not all show).')
    endpoint('/generation/drafts/{id}/fit','post','measureDeckSlide',ref('DeckSlideFit'),obj({'section':ref('GenerationSection')},['section']),
             description='How one slide as it stands in the editor sits on this deck, and the layouts that would hold it whole. Nothing is saved or drawn into a file. A section whose id the deck does not have is measured as a slide added at the end. `deck_not_editable` as for the export quote.')
    frame=obj({'field':{'enum':['heading','body','picture']},**{side:{'type':'number'} for side in 'xywh'}},['field','x','y','w','h'])
    models.update({
        'DeckRenderSlide':obj({'index':{**I,'description':'The slide\'s position in the deck, from 0.'},'key':{**S,'description':'What its picture is made from: the same key is the same picture.'},'url':{**S,'description':'The picture, 1280 by 720 px.'},'thumb_url':{**S,'description':'The picture, 96 by 54 px.'},
                               'frames':{**arr(frame),'description':'Where the slide\'s heading, body and picture lie, as fractions of the slide.'},'fits':B,'letters_over':{**I,'description':'Letters of this slide that do not show.'}},
                              ['index','key','url','thumb_url','frames','fits','letters_over']),
        'DeckRender':obj({'status':{'enum':['none','queued','running','done','failed','stale'],'description':'`none`: nothing has been asked for, or it has gone; POST asks. `queued` and `running`: a task will draw this version or a later one. `done`: `slides` are this version. `failed`: see `error`. `stale`: this version was not drawn and the deck has moved on.'},
                          'version':I,'slides':arr(ref('DeckRenderSlide')),'error':{**nullable_string,'description':'Why the last try failed: `render_deck_interrupted` is worth asking again, `pinned_asset_expired` is not until the picture is changed.'}},
                         ['status','version','slides','error']),
    })
    endpoint('/generation/drafts/{id}/render','get','getDeckRender',ref('DeckRender'),
             description='How the drawing of this version of the deck stands; the draft\'s current one without `version`. Reads only. Answers `feature_unavailable` with the deck editor off.')
    paths['/generation/drafts/{id}/render']['get']['parameters'].append({'name':'version','in':'query','schema':{'type':'integer','minimum':1}})
    endpoint('/generation/drafts/{id}/render','post','requestDeckRender',obj({'task_id':UUID,'status':{'enum':['queued','running','done','failed']}},['task_id','status']),obj({'version':I},['version']),code='202',
             description='Have this version of the deck drawn, in a queue of its own and free, when a field is committed: not on every autosave. A newer ask replaces one still queued. Only the slides that changed are drawn. `version_conflict`; `deck_not_editable`; `lane_busy` (429, retryable) past the day\'s budget or with three tasks waiting.')
    for suffix,operation,about in (('png','getDeckSlide','1280 by 720 px'),('thumb.png','getDeckSlideThumb','96 by 54 px')):
        route=f'/generation/drafts/{{id}}/slides/{{key}}.{suffix}'
        endpoint(route,'get',operation,S,description=f'A slide already drawn, {about}, inline. Nothing is drawn for this request: anything else is 404.')
        paths[route]['get']['parameters'].append({'name':'key','in':'path','required':True,'schema':{'type':'string'}})
        paths[route]['get']['responses']['200']={'description':'Private PNG; no-store','content':{'image/png':{'schema':{'type':'string','format':'binary'}}}}
    models['DeckPhotoTask']=obj({'task_id':UUID,'status':{'enum':['queued','running','done','failed']},'action':{'enum':['fill','next','upload','search']},
                                 'result':{'type':['object','null'],'description':'Once done: `version`, the draft\'s new version to read back, and counts and ids only (`added`, `asked`, `no_room`, `unmatched`, `failed` for a fill; `asset_id` for next and upload; `found` for a search).'},
                                 'error':nullable_string},['task_id','status','action','result','error'])
    endpoint('/generation/drafts/{id}/photos','post','changeDeckPictures',obj({'task_id':UUID,'status':{'enum':['queued','running','done','failed']}},['task_id','status']),
             obj({'action':{'enum':['fill','next','upload','search','remove']},'version':I,'section_id':S,'asset_id':UUID,'query':{**S,'maxLength':200},'style':{'enum':['photo','illustration']}},['action','version']),code='202',
             description='A drawn deck\'s pictures changed in the slide editor, free and never an AI edit. `remove` (a slide\'s picture off, kept first among its candidates) answers 200 with the draft. The rest answer 202 with a picture task to follow: `fill` gives slides with none a picture where their words still all show (3 a day), `next` puts a slide\'s `asset_id` candidate, or its first, on it, `upload` makes the customer\'s uploaded `asset_id` a slide\'s picture, `search` offers four for a slide from English `query` words (10 a day, 5 a minute). A slide that would lose words to a picture is refused (`picture_no_room`), never cut. Each that lands is a new version of the draft. `photos_limit` (429, `limit_kind` fill, search, search_minute or deck) past a cap; `photos_unavailable` without the photo library; `deck_pictures_complete`; `lane_busy` with one already running; `version_conflict`; `generation_running` while a send is under way; `feature_unavailable` with the switch off.')
    paths['/generation/drafts/{id}/photos']['post']['responses']['200']={'description':'`remove`: the draft','content':{'application/json':{'schema':ref('GenerationDraft')}}}
    endpoint('/generation/drafts/{id}/photos/{task}','get','getDeckPictureTask',ref('DeckPhotoTask'),description='How a picture task stands. `error` names why one failed (`picture_unavailable`, `picture_no_room`, `photos_unavailable`, `invalid_image`).')
    paths['/generation/drafts/{id}/photos/{task}']['get']['parameters'].append({'name':'task','in':'path','required':True,'schema':UUID})
    endpoint('/generation/drafts/{id}/pictures/{asset}.jpg','get','getDeckPicture',S,description='One of the deck\'s own pictures, as it wears it or has it on offer, inline. Anything else is 404.')
    paths['/generation/drafts/{id}/pictures/{asset}.jpg']['get']['parameters'].append({'name':'asset','in':'path','required':True,'schema':UUID})
    paths['/generation/drafts/{id}/pictures/{asset}.jpg']['get']['responses']['200']={'description':'Private JPEG','content':{'image/jpeg':{'schema':{'type':'string','format':'binary'}}}}
    endpoint('/generation/drafts/{id}/design','post','setDeckDesign',ref('GenerationDraft'),obj({'version':I,'design':S},['version','design']),
             description='Another design for a drawn deck, from `/studio/deck-designs`: a new version of the draft that changes its look and nothing else. `invalid_parameters` for a design not listed; `version_conflict`; `generation_running` while a send is under way.')
    cover_lines={**arr({'type':'string','maxLength':160}),'maxItems':8,'description':'Lines as they go on a title slide, label and all ("Tayyorladi: …").'}
    deck_locale={'enum':['en','uz','ru'],'description':'The language of the deck the lines were written for: their labels are in it.'}
    cover_roles={**arr({'anyOf':[{'enum':['made','checked','group','school']},{'type':'null'}]}),'maxItems':8}
    models.update({
        'CoverLines':obj({'lines':cover_lines,'locale':{'anyOf':[deck_locale,{'type':'null'}],'description':'The language of the deck the lines were written for; null when the client did not say.'},
                          'roles':{**cover_roles,'description':'One per line, in step with `lines`: the Cover sheet row it was kept from, null where the client did not say.'}},['lines','locale','roles']),
        'LatinPreview':obj({'texts':arr(S),'changed':B},['texts','changed']),
    })
    endpoint('/studio/cover-lines','get','getCoverLines',ref('CoverLines'),description='The cover lines this account asked to keep for its next decks, their language and the row of each; [], null and [] when none. New decks in that language also carry them on their title slide for what neither their description nor their own cover says (who made it, who checks it, the class, the school), in the room the description leaves: a line with a row says that row, one without says what its words do. `feature_unavailable` with the deck editor off.')
    endpoint('/studio/cover-lines','post','rememberCoverLines',ref('CoverLines'),obj({'lines':cover_lines,'locale':deck_locale,'roles':{**cover_roles,'description':'The Cover sheet row of each line: who made it, who checks it, the class or group, the school; null for a line it does not say. One per line given, a blank line\'s included (it goes with its line); all null without it.'}},['lines']),description='Keep these 1–8 lines of ≤160 characters (packed at rest) for the next decks, with the language of the deck they were written for and the row of each. `invalid_parameters` otherwise, for a language not listed, or for roles that are not one per line or not one of those.')
    endpoint('/studio/cover-lines','delete','forgetCoverLines',ref('CoverLines'),description='Forget the kept cover lines: answers as a GET with none kept, `{"lines": [], "locale": null, "roles": []}`.')
    endpoint('/studio/latin','post','previewLatin',ref('LatinPreview'),obj({'texts':{**arr(S),'minItems':1,'maxItems':40}},['texts']),description='Each text in Uzbek Latin letters as a send keeps it (scripts.to_script), at most 12 000 characters in all. Saves nothing.')
    paths['/generation/drafts/{id}']['patch']['responses']['413']={'description':'`payload_too_large`: a deck draft body over 128 KiB (other drafts: `invalid_request` over 32 KiB). Nothing is saved.','content':{'application/json':{'schema':obj({'error':ref('Error')})}}}
    endpoint('/generation/jobs/{id}/retry-quote','post','quoteGenerationRetry',ref('Quote'),obj({}),code='201',description='Review a fresh quote for an unchanged failed generation. Completed provider batches may be reused only within this explicit retry chain; confirmation and allowance checks still apply.')
    endpoint('/generation/drafts/{id}/generate','post','generateDraft',ref('Job'),obj({'quote_id':UUID},['quote_id']),code='201')
    for path,kind in [('/workflows','Workflow'),('/templates','Template'),('/editor/form-templates','FormTemplate')]:
        listing=obj({'results':arr(ref('SavedDefinition')),'limit':I,'published':arr(template)},['results','limit','published'])
        request=obj({'name':S,'steps':arr(ref('WorkflowStep')),'content':O,'output_locale':S},['name'])
        endpoint(path,'get','list'+kind+'s',listing)
        endpoint(path,'post','create'+kind,ref('SavedDefinition'),request,code='201')
        endpoint(path+'/{id}','get','get'+kind,ref('SavedDefinition'))
        endpoint(path+'/{id}','patch','update'+kind,ref('SavedDefinition'),obj({**request['properties'],'version':I},['name','version']))
        endpoint(path+'/{id}','delete','delete'+kind,deleted)
    endpoint('/workflows/{id}/quote','post','quoteWorkflow',ref('WorkflowQuote'),obj({'input_ids':arr(UUID)},['input_ids']))
    endpoint('/workflows/{id}/run','post','runWorkflow',ref('WorkflowRun'),obj({'input_ids':arr(UUID),'version':I,'confirmed':{'const':True},'confirmation_token':S},['input_ids','version','confirmed','confirmation_token']),description='Each step consumes the previous result. Failure stops subsequent steps; successful steps remain charged.')
    endpoint('/education/projects','get','listEducationProjects',obj({'results':arr(ref('EducationProject')),'limit':I,'retention_days':I},['results','limit','retention_days']))
    endpoint('/education/projects','post','createEducationProject',ref('EducationProject'),obj({'draft_id':UUID,'title':S,'save_consent':{'const':True}},['draft_id','save_consent']),code='201')
    endpoint('/education/projects/{id}','get','getEducationProject',ref('EducationProject'))
    endpoint('/education/projects/{id}','patch','extendEducationProject',ref('EducationProject'),obj({'version':I,'save_consent':{'const':True}},['version','save_consent']))
    endpoint('/education/projects/{id}','delete','deleteEducationProject',deleted)
    endpoint('/education/projects/{id}/practice','post','submitPractice',ref('PracticeResult'),obj({'answers':{'type':'object','additionalProperties':S}},['answers']),description='Exact-match practice feedback; not a final grade.')
    endpoint('/shares','get','listShares',obj({'results':arr(ref('ShareGrant'))},['results']))
    endpoint('/shares','post','createShare',ref('ShareGrant'),obj({'artifact_id':UUID,'expires_hours':{'type':'integer','minimum':1,'maximum':24}},['artifact_id']),description='Only learner_material/public_preview artifacts from explicitly shareable teacher features may be shared. Teacher-only content is denied even for legacy incorrect roles or existing bearer links. The bearer URL is returned only when created.')
    endpoint('/shares/{id}','get','getShare',ref('ShareGrant'))
    endpoint('/shares/{id}','delete','revokeShare',ref('ShareGrant'))
    endpoint('/shared/{token}','get','downloadSharedArtifact',S,public=True)
    paths['/shared/{token}']['get']['parameters']=[{'name':'token','in':'path','required':True,'schema':S}]
    paths['/shared/{token}']['get']['responses']['200']={'description':'Role-restricted bearer-link attachment, no-store','content':{'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}}
    document=models['EditorDocument']
    models['EditorDocumentRow']={**obj({name:value for name,value in document['properties'].items() if name!='commands'},[name for name in document['required'] if name!='commands']),'description':'A draft as a list shows it: without its marks, which only the draft itself answers with.'}
    endpoint('/editor/documents','get','listEditorDocuments',obj({'results':arr(ref('EditorDocumentRow'))},['results']))
    endpoint('/editor/documents','post','createEditorDocument',ref('EditorDocument'),obj({'file_id':UUID},['file_id']),code='201',description='One draft per account and file: 201 for a new one, 200 with the marks already there for a file opened before. A file the editor cannot open is `unsupported_file`, with `message_params.reason` one of `password`, `signed`, `pptx_upload`, `not_pdf` when it is known. A file of this account that has run out is `file_expired` (410); one the customer deleted, is unknown or belongs to another account is `file_unavailable` (404). A file kept as the source of an AI document, past its own day, is `file_expired` (410) with `message_params.reason` `kept_for_document`: it is still stored, only for changing that document, so it is never said to be deleted or run out.')
    paths['/editor/documents']['post']['responses']['200']=paths['/editor/documents']['post']['responses']['201']
    paths['/editor/documents']['post']['responses']['410']={'description':'`file_expired`: the file has run out and has to be sent again. With `message_params.reason` `kept_for_document` it is still stored, but only for changing the AI document made from it, and is opened here no more.','content':{'application/json':{'schema':obj({'error':ref('Error')})}}}
    endpoint('/editor/documents/{id}','get','getEditorDocument',ref('EditorDocument'))
    endpoint('/editor/documents/{id}','patch','updateEditorDocument',ref('EditorDocument'),obj({'version':I,'commands':arr(ref('EditorCommand')),'input_ids':arr(UUID),'device':{'type':'string','maxLength':40}},['version','commands']))
    conflict=lambda description:{'description':description,'content':{'application/json':{'schema':obj({'error':ref('Error')})}}}
    paths['/editor/documents/{id}']['patch']['responses']['400']=conflict('Invalid request. `invalid_editor_command`: one change cannot be saved. `message_params` has `index`, its position in `commands` counted from 0, and `code`, why it was refused. Nothing is saved.')
    paths['/editor/documents/{id}']['patch']['responses']['409']=conflict('`version_conflict`: the draft changed elsewhere. `message_params` has `updated_at`, `device` and the marks each side holds, `theirs` and `mine`. Nothing is saved.')
    paths['/editor/documents/{id}']['patch']['responses']['413']={'description':'`payload_too_large`: the draft measures over `limits.bytes`, or the body over 128 KiB. Nothing is saved.','content':{'application/json':{'schema':obj({'error':ref('Error')})}}}
    endpoint('/editor/documents/{id}','delete','deleteEditorDocument',deleted)
    models.update({
        'QuoteCost':obj({'kind':{'enum':['file_task','included','none'],'description':'`file_task`: this send uses one of the week\'s file tasks. `included`: the plan has no weekly limit. `none`: it uses nothing, as the same file already exists or is being made or, with `count_once` on, this draft has been counted this week.'},
                         'left':{'type':['integer','null'],'description':'File tasks left this week, before this send; null when `included`.'},'limit':{'type':['integer','null']}},['kind','left','limit']),
        'BlackoutPage':obj({'page':{**I,'description':'Numbered as uploaded.'},'keeps_text':{**B,'description':'Its boxes are blacked out and the rest of the page stays text. Otherwise the page becomes a picture, and the send asks consent for it.'},
                            'reason':{'enum':['vector','engine','large','scan','image','mark','invalid','refused','left','others','black','parts'],'description':'`vector` when it keeps its text. Why it becomes a picture otherwise: `scan` its words are drawn over a picture of the page, `image` a box covers a picture, `mark` a box is under another change of this draft, `left` words in a box would stay readable, `others` the page would change outside its boxes (a table border or a panel that a box touches), `black` a box would not come out black, `engine` this black-out is off, `large`, `refused`, `parts`, `invalid` (the send refuses that box).'}},['page','keeps_text','reason']),
        'BlackoutCheck':obj({'status':{'enum':['done','queued','running','failed','none'],'description':'`done` when every page with a box has its answer in `pages`; `queued`/`running` while a check finds the rest (ask again with GET); `failed` when the last check failed (`error`), and `none` when none has been asked for since the boxes changed (POST asks).'},
                             'version':I,'pages':arr(ref('BlackoutPage')),'error':{'type':['string','null']}},['status','version','pages','error']),
        'EditorQuoteSummary':obj({'changes_by_page':{'type':'object','additionalProperties':I,'description':'How many changes each page holds, by its number in the file as uploaded. A form field or a new page order belongs to no page.'},
                                  'pages_before':I,'pages_after':I,'raster_pages':{**arr(I),'description':'The pages, numbered as uploaded, that will become pictures for their black-out: every page with a box that a check (`/editor/documents/{id}/blackout-check`) has not found to keep its words. A page being deleted is not among them.'},
                                  'size_estimate':{**I,'description':'About how many bytes the file comes to. In a chat, a file over 50 MB arrives as a link.'},'kept_until':{**DT,'description':'When a file made now would expire.'},'cost':ref('QuoteCost')},
                                 ['changes_by_page','pages_before','pages_after','raster_pages','size_estimate','kept_until','cost']),
    })
    endpoint('/editor/documents/{id}/quote','post','quoteEditorDocument',{'allOf':[ref('Quote'),obj({'summary':ref('EditorQuoteSummary')},[])]},
             obj({'version':I,'deliver':{'enum':['chat','download'],'description':'Where the file goes: this is a send of the stored draft, by a pointer to it. The Quote holds no marks and comes with `summary`. Left out by the web from before these sends, whose quote carries the marks.'},'accept_rasterization':B},['version']),code='201',
             description='One send of the stored draft: one quote, one job, one file task. The marks are read again at submission and when the job runs; if they have changed since, that is `version_conflict` and nothing is counted. A send identical to the last file made, or to the one being made, returns that job rather than a new one.')
    endpoint('/editor/documents/{id}/blackout-check','get','getBlackoutCheck',ref('BlackoutCheck'),description='Which pages with a black-out box keep their text in a send of the stored draft as it is saved now, and which become pictures. Nothing is queued.')
    endpoint('/editor/documents/{id}/blackout-check','post','checkBlackout',ref('BlackoutCheck'),description='The same, with a check queued for the pages not known yet: 202 while it runs. A free task of the editor lane (`lane_busy` past the day\'s budget). The quote asks consent for the pages a check has not found to keep their text.')
    paths['/editor/documents/{id}/blackout-check']['post']['responses']['202']=paths['/editor/documents/{id}/blackout-check']['post']['responses']['200']
    paths['/editor/documents/{id}/blackout-check']['get']['responses']['202']=paths['/editor/documents/{id}/blackout-check']['get']['responses']['200']
    paths['/editor/documents/{id}/quote']['post']['responses']['400']=conflict('`rasterization_consent_required`: pages would become pictures and `accept_rasterization` was not true; `message_params.pages` lists them. `editor_text_overflow`: a text does not fit its page; `message_params.index` is its position in `commands`, counted from 0. `invalid_editor_command`, as on saving. Nothing is quoted.')
    paths['/editor/documents/{id}/quote']['post']['responses']['409']=conflict('`version_conflict`: the draft changed elsewhere. `message_params` has `updated_at`, `device` and `theirs`, the marks it holds now; the request carries no marks, so the client counts its own. `telegram_link_required`: `deliver` is `chat` and the account has no Telegram. Nothing is quoted.')
    paths['/editor/documents/{id}/quote']['post']['responses']['429']=conflict('`weekly_file_limit`: this week\'s file tasks are used up. `send_limit`: too many sends for now, `retryable`; `message_params` has `limit` and `per`, `day` for this draft or `hour` for the account. Nothing is quoted.')
    endpoint('/billing/subscription','get','getSubscription',ref('SubscriptionState'))
    endpoint('/billing/transactions','get','getTransactions',obj({'results':arr(ref('Payment'))},['results']))
    channel_state=obj({'required':B,'joined':B,'channels':arr(obj({'title':S,'url':S,'joined':B},['title','url','joined']))},['required','joined','channels'])
    endpoint('/channels','get','getRequiredChannels',channel_state,description='Telegram channels a Free or Plus account must join before using a service (Premium is never asked). When required and not joined, task requests fail with channels_required and the same channels in message_params.')
    endpoint('/channels/check','post','checkRequiredChannels',channel_state,obj({}),description="Ask Telegram again after the customer says they've joined.")
    endpoint('/billing/checkout','post','createCheckout',ref('Checkout'),obj({'plan':{'enum':['plus','premium']},'term':{'enum':['month','year'],'description':'month: 30 days at today\'s price; year: 365 days at the yearly price, paid once.'}},['plan']),code='201',description='Open an automatic payment for a plan at inPAY and return its payment page; 200 with the one already open for the same plan, term and price.')
    endpoint('/billing/checkout/{id}','get','getCheckout',ref('Checkout'),public=True,description='Where an automatic payment stands. Open without signing in, for the page inPAY returns the customer to; asking while it is pending makes the server ask inPAY, at most every few seconds.')
    endpoint('/billing/renewal','get','getRenewal',ref('AutoRenewalState'),description='The customer\'s card saved through inPAY Avto PAY (on the website or in the bot), and its monthly renewal.')
    endpoint('/billing/renewal','post','turnOnRenewal',ref('AutoRenewalState'),description='Turn monthly renewal on again from the saved card, for the plan paid now, from the end of the paid time. 409 renewal_unavailable without a paid plan.')
    endpoint('/billing/renewal','delete','turnOffRenewal',ref('AutoRenewalState'),description='Turn monthly renewal off: the plan runs to its end and is not charged again. The card stays saved.')
    endpoint('/billing/cards','post','saveCard',ref('SavedCardState'),obj({'plan':{'enum':['plus','premium']},'card_number':{**S,'description':'16 digits; spaces and dashes are ignored. Sent to inPAY once, never stored.'},'expiry':{**S,'description':'MM/YY or MMYY.'},'phone':{**S,'description':'The phone the card\'s SMS go to: 998XXXXXXXXX, +998 …, or nine digits.'}},['plan','card_number','expiry','phone']),code='201',description='Save an Uzcard or Humo card, to pay for the plan once it is saved and renew it every month: inPAY texts a code to the card\'s phone (`binding`). Confirm it with POST /billing/cards/{id}/verify. Asking again sends a new code and lets the card before it go.')
    endpoint('/billing/cards/{id}/verify','post','verifySavedCard',ref('SavedCardState'),obj({'code':S},['code']),description='Confirm the code inPAY texted: the card is saved (`active`), its plan is paid for once (`charge`), and renewal turns on when that goes through.')
    endpoint('/billing/cards/{id}','get','getSavedCard',ref('SavedCardState'),description='Where a card being saved stands; once it is saved its plan is paid for, once. `charge` is that first month.')
    endpoint('/billing/cards/{id}','delete','removeSavedCard',ref('AutoRenewalState'),description='Remove a saved card at inPAY: nothing is charged to it again, and its renewal stops.')
    endpoint('/billing/cards/{id}/charge','post','chargeSavedCard',ref('CardCharge'),obj({'plan':{'enum':['plus','premium']},'renew':B},['plan']),description='Pay for a plan from a card saved on the website, in one tap. With `renew`, renewal turns on from it once paid. A second tap within two minutes returns the first charge.')
    endpoint('/billing/manual','get','getManualPayment',ref('ManualPaymentOptions'),description='The ways to pay: card transfer to the owner, reviewed by hand, and automatic payment through inPAY. The card is shown only to signed-in customers.')
    endpoint('/billing/manual','post','createManualPayment',ref('ManualPayment'),obj({'plan':{'enum':['plus','premium']},'term':{'enum':['month','year'],'description':'month: 30 days at today\'s price; year: 365 days at the yearly price, paid once.'}},['plan']),code='201')
    endpoint('/billing/manual/{id}','get','getManualPaymentDetail',ref('ManualPayment'))
    endpoint('/billing/manual/{id}','delete','cancelManualPayment',ref('ManualPayment'))
    endpoint('/billing/manual/{id}/receipt','post','uploadManualPaymentReceipt',ref('ManualPayment'),obj({}),description='The transfer receipt: a JPG/PNG photo or a PDF, at most 10 MB, with an optional note.')
    contact=obj({'username':S,'url':S},['username','url'])
    company=obj({'name':S,'tin':S,'address':S,'phone':S,'email':S},['name','tin','address','phone','email'])
    endpoint('/contacts','get','getContacts',obj({'support':contact,'ads':contact,'bot':contact,'company':company},['support','ads','bot','company']),public=True,description='The Telegram accounts for support and for advertising or partnerships, as set in the admin, empty when not set; the bot (its public username and t.me link, empty when not set); and the company\'s legal details (name, taxpayer number, address, phone, email), the phone and email empty when not set.')
    ndt={'type':['string','null'],'format':'date-time'}
    reward=obj({'tier':I,'months':I,'invites':I,'days':I,'starts_at':ndt,'ends_at':ndt,'created_at':DT},['tier','months','invites','days','starts_at','ends_at','created_at'])
    next_reward=obj({'tier':I,'months':I,'invites':{**I,'description':'Counted friends this reward needs in all.'},'have':{**I,'description':'Friends counted toward this reward so far, 0 to `step`.'},'remaining':I},['tier','months','invites','have','remaining'])
    endpoint('/referrals','get','getReferrals',obj({'code':S,'url':nullable_string,'rewards_count':{**I,'description':'Every friend ever counted, including those from before invitations earned Plus.'},'pending_count':{**I,'description':'Friends who joined with the link and have not been counted yet.'},'monthly_cap':I,'qualification':S,'sandbox':B,
        'step':{**I,'description':'Counted friends per reward.'},'counted':{**I,'description':'Friends counted toward Plus months.'},'counted_this_month':I,'month_full':{**B,'description':'This month\'s friends are all counted; new ones count from `next_month`.'},'next_month':{**DT,'description':'The start of the next calendar month, Tashkent time.'},'waiting_next_month':{**I,'description':'Friends who finished a task but wait for next month\'s room.'},
        'next_reward':next_reward,'rewards':arr(reward)},['code','url','rewards_count','pending_count','monthly_cap','qualification','sandbox','step','counted','counted_this_month','month_full','next_month','waiting_next_month','next_reward','rewards']),
        description='Invite friends, earn Plus. A friend counts after opening the bot with `url` and finishing a first task, at most `monthly_cap` a calendar month (Tashkent). Every `step` counted friends earn Plus, one month more each time: 1 month, then 2, then 3. The months follow any paid period. Reading this counts the friends who are due.')
    endpoint('/referrals','post','claimReferral',obj({'id':I,'status':S}),obj({'code':S},['code']))
    endpoint('/artifacts/{id}/deliver','post','deliverArtifactToTelegram',ref('BotDelivery'),obj({}),code='201')
    endpoint('/artifacts/{id}/link','post','createArtifactDownloadLink',obj({'url':{**S,'description':'`/api/v1/artifacts/{id}/download?link=…`, which needs no session.'},'name':S,'expires_in':{**I,'description':'Seconds the link works for.'}},['url','name','expires_in']),obj({}),
        description='A download link for Telegram to fetch the file itself (the Mini App\'s WebApp.downloadFile), without the session cookie. It serves this one result of this account for `expires_in` seconds, and stops when the account signs out everywhere. Refused with `file_expired` (410) for a file that is gone.')
    local_asset=obj({'id':UUID,'name':S,'mime_type':S,'size_bytes':I,'download_url':S,'preview_url':nullable_string,'expires_at':KEPT_DT})
    local_message=obj({'id':UUID,'direction':S,'text':S,'buttons':arr(arr(obj({'label':S,'callback_data':nullable_string,'url':nullable_string}))),'asset':{'anyOf':[local_asset,{'type':'null'}]},'created_at':DT},['id','direction','text','buttons','asset','created_at'])
    local_history=obj({'sandbox':B,'transport':S,'messages':arr(local_message)},['sandbox','transport','messages'])
    for method,operation in [('get','getLocalTelegram'),('post','sendLocalTelegram'),('delete','clearLocalTelegram')]:
        endpoint('/telegram/local/messages',method,operation,local_history,obj({'text':S,'callback_data':S}) if method=='post' else None,description='Offline bot transport, only sandbox test accounts. No Telegram network message is sent.')
    paths['/telegram/local/messages']['post']['requestBody']['content']['multipart/form-data']={'schema':obj({'file':{'type':'string','format':'binary'}},['file'])}
    paths['/billing/manual/{id}/receipt']['post']['requestBody']['content']={'multipart/form-data':{'schema':obj({'file':{'type':'string','format':'binary'},'note':{'type':'string','maxLength':120}},['file'])}}
    for path in ['/batches','/generation/drafts/{id}/generate','/workflows/{id}/run','/education/projects/{id}/practice','/artifacts/{id}/deliver']:
        paths[path]['post']['parameters'].append({'name':'Idempotency-Key','in':'header','required':True,'schema':{'type':'string','minLength':8,'maxLength':128}})


def schema():
    models={
        'User':obj({'id':UUID,'telegram_user_id':{'type':['string','null']},'email':{'type':['string','null']},'email_verified':B,'google_email':{'type':['string','null']},'login_methods':obj({'email':B,'google':B,'telegram':B},['email','google','telegram']),'display_name':S,'username':S,'locale':{'enum':['en','uz','ru']},'mode':{'enum':['general','student','school','teacher']},'time_zone':S,'timezone':S,'preferences':{'type':'object'},'plan':{'enum':['free','plus','premium']},'is_test':B,'created_at':DT},['id','display_name','locale','plan']),
        'Session':obj({'authenticated':B,'user':{'anyOf':[ref('User'),{'type':'null'}]},'csrf_token':S,'development_login_enabled':B},['authenticated','user','csrf_token','development_login_enabled']),
        # A weekly allowance: limit and remaining are null on a plan with no limit.
        'WeeklyAllowance':obj({'limit':{'type':['integer','null']},'used':I,'remaining':{'type':['integer','null']}},['limit','used','remaining']),
        'Usage':obj({'plan':S,'week':obj({'starts_at':DT,'resets_at':DT,'time_zone':S},['starts_at','resets_at','time_zone']),'ai_documents':ref('WeeklyAllowance'),'file_jobs':ref('WeeklyAllowance'),'edits_per_file':{'type':['integer','null']},'resets_at':DT},['plan','week','ai_documents','file_jobs','edits_per_file','resets_at']),
        'Asset':obj({'id':UUID,'name':S,'size_bytes':I,'page_count':I,'mime_type':S,'state':S,'expires_at':KEPT_DT,'encrypted':B,'preview_url':{'type':['string','null']},'password_secret_id':{'type':['string','null']}},['id','name','size_bytes','page_count','mime_type','state','expires_at']),
        'Artifact':obj({'id':UUID,'file_id':{**UUID,'description':'The stored file itself, as `POST /editor/documents` takes it.'},'name':S,'size_bytes':I,'page_count':I,'mime_type':S,'state':S,'expires_at':SERVED_DT,'role':S,'preview_url':{'type':['string','null']},'download_url':S},['id','file_id','name','size_bytes','mime_type','download_url']),
        'Error':obj({'code':S,'message_key':S,'message':S,'message_params':{'type':'object'},'request_id':S,'field_errors':{'type':'object'},'retryable':B},['code','message_key','message','retryable']),
        'Feature':obj({'id':S,'name':S,'label_key':S,'category':S,'release':S,'enabled':B,'eligible':B,'plans':{'type':'object'},'parameters':{'type':'object'},'capabilities':{'type':'object'},'environment':S},['id','name','enabled','eligible','parameters']),
        # A discount while it runs: the lower price, the regular one it is
        # taken from, the whole per cent off and its last day (Asia/Tashkent).
        'PlanDiscount':obj({'price':I,'regular':I,'percent':I,'until':{'type':'string','format':'date'}},['price','regular','percent','until']),
        'PlanYearly':obj({'price':{**I,'description':'So\'m paid at once for 365 days. No discount lowers it.'},'per_month':{**I,'description':'The price spread over twelve months, to the nearest so\'m.'},'regular':{**I,'description':'Twelve months at the regular monthly price.'},'percent':{**I,'description':'Whole per cent saved against `regular`, rounded down; at least 1.'},'days':I},['price','per_month','regular','percent','days']),
        # `price_uzs` is the regular so'm price, null when not for sale; `limits.price_uzs` carries it too.
        'Plan':obj({'id':S,'name':S,'price_uzs':{'type':['integer','null']},'discount':{'anyOf':[ref('PlanDiscount'),{'type':'null'}]},'yearly':{'anyOf':[ref('PlanYearly'),{'type':'null'}]},'limits':{'type':'object'},'features':arr(S)},['id','name','price_uzs','discount','limits','features']),
        'Quote':obj({'id':UUID,'quote_id':UUID,'quote_version':S,'feature_id':S,'plan_version_id':S,'tariff_version_id':S,'input_fingerprints':arr(obj({'id':UUID,'sha256':S})), 'normalized_parameters':{'type':'object'},'affordable':B,'usage':obj({'ai_documents':ref('WeeklyAllowance'),'file_jobs':ref('WeeklyAllowance'),'edits_per_file':{'type':['integer','null']},'resets_at':DT}),'expires_at':DT,'output_expectations':{'type':'object'},'limitations':arr(S),'plan':S},['id','quote_id','feature_id','affordable','expires_at']),
        'Job':obj({'id':UUID,'feature_id':S,'status':{'enum':['queued','running','finalizing','succeeded','failed','canceled','expired','no_op']},'created_at':DT,'started_at':{'type':['string','null'],'format':'date-time'},'completed_at':{'type':['string','null'],'format':'date-time'},'input_files':arr(ref('Asset')),'artifacts':arr(ref('Artifact')),'error':{'anyOf':[ref('Error'),{'type':'null'}]},'warnings':arr(S),
                   'per_command':{**arr(obj({'index':{**I,'description':'Its position in the draft\'s `commands`, from 0.'},'status':{'enum':['applied','skipped'],'description':'`skipped`: its page was deleted in the same send.'},'engine':S},['index','status','engine'])),'description':'What a send from the editor did with each change, once it has run.'},
                   'rasterized_pages':{**arr(I),'description':'The pages, numbered as uploaded, that became pictures in a send from the editor.'},
                   'parameters':{'type':'object'},'origin_channel':S,
                   'rating':{'anyOf':[ref('JobRating'),{'type':'null'}],'description':'Only from `GET /jobs/{id}`: how the service that made this task\'s file was rated, null for a task that is not rated (not succeeded, no file, an outline, or slides sent again from the deck editor).'}},['id','feature_id','status','created_at','input_files','artifacts','error','warnings']),
        'JobRating':obj({'service':{**S,'description':'The feature id the task was made with.'},'category':{**S,'description':'Its AI category, empty for none.'},
                         'stars':{'type':['integer','null'],'minimum':1,'maximum':5},'comment':S,'rated_at':{'type':['string','null'],'format':'date-time'},
                         'ask':{**B,'description':'Ask for stars now: the question was asked (in the bot, or by opening this page within a day of the task finishing, which asks it) and is neither answered nor put off. A person is asked about one service at most once a fortnight, and at most once a day in all.'},
                         'asks_comment':{**B,'description':'Rated below five stars: ask what to improve.'}},
                        ['service','category','stars','comment','rated_at','ask','asks_comment']),
    }
    paths={}
    def endpoint(path,method,operation,response,request=None,public=False,code='200',description=''):
        value={'operationId':operation,'description':description,'responses':{code:{'description':'Success','content':{'application/json':{'schema':response}}},'400':{'description':'Invalid request','content':{'application/json':{'schema':obj({'error':ref('Error')})}}},'401':{'description':'Authentication required'},'403':{'description':'Permission or CSRF validation failed'},'409':{'description':'State conflict or quota unavailable'}},'security':[] if public else [{'customerSession':[]}]}
        if request: value['requestBody']={'required':True,'content':{'application/json':{'schema':request}}}
        parameters=[]
        if '{id}' in path: parameters.append({'name':'id','in':'path','required':True,'schema':UUID})
        if method in ('post','patch','delete'): parameters.append({'name':'X-CSRFToken','in':'header','required':True,'schema':S})
        if path=='/jobs' and method=='post': parameters.append({'name':'Idempotency-Key','in':'header','required':True,'schema':{'type':'string','minLength':8,'maxLength':128}})
        if parameters: value['parameters']=parameters
        paths.setdefault(path,{})[method]=value
    endpoint('/auth/session','get','getSession',ref('Session'),public=True)
    endpoint('/auth/session','delete','logout',ref('Session'),public=True)
    endpoint('/auth/dev-login','post','developmentLogin',ref('Session'),obj({'locale':S}),True,description='Explicit loopback development-only login; unavailable outside DEBUG.')
    antibot_token={'type':'string','maxLength':2048,'writeOnly':True,'description':'Fresh Turnstile proof with action customer_auth; required when web anti-bot verification is enabled.'}
    endpoint('/auth/telegram/miniapp','post','exchangeMiniApp',ref('Session'),obj({'init_data':S,'antibot_token':antibot_token},['init_data']),True)
    endpoint('/auth/telegram/keyboard','post','exchangeTelegramKeyboard',ref('Session'),obj({'token':S,'antibot_token':antibot_token},['token']),True)
    challenge=obj({'id':UUID,'status':S,'expires_at':DT,'telegram_url':S,'browser_hint':S})
    endpoint('/auth/browser/challenges','post','createLoginChallenge',challenge,obj({'intent':{'enum':['login','link']},'antibot_token':antibot_token}),True,'201')
    endpoint('/auth/browser/challenges/{id}','get','getLoginChallenge',challenge,public=True)
    endpoint('/auth/browser/challenges/{id}/exchange','post','exchangeLoginChallenge',ref('Session'),obj({}),True)
    provider=obj({'enabled':B,'configured':B},['enabled','configured'])
    endpoint('/auth/providers','get','getAuthProviders',obj({'email':provider,'google':provider,'telegram':provider,'antibot':obj({'enabled':B,'configured':B,'site_key':S,'binding':S},['enabled','configured','site_key','binding'])},['email','google','telegram','antibot']),public=True)
    sent=obj({'status':{'const':'verification_sent'},'challenge_id':UUID},['status','challenge_id'])
    password={'type':'string','minLength':12,'maxLength':128,'writeOnly':True}
    email={'type':'string','format':'email','maxLength':254}
    verification=obj({'challenge_id':UUID,'code':{'type':'string','pattern':'^[0-9]{8}$','writeOnly':True}},['challenge_id','code'])
    endpoint('/auth/email/register','post','registerEmail',sent,obj({'email':email,'password':password,'display_name':S,'locale':S,'antibot_token':antibot_token},['email','password']),public=True)
    endpoint('/auth/email/verify','post','verifyEmail',ref('Session'),verification,public=True)
    endpoint('/auth/email/link','post','linkEmail',sent,obj({'email':email,'password':password,'antibot_token':antibot_token},['email','password']))
    endpoint('/auth/email/login','post','loginEmail',ref('Session'),obj({'email':email,'password':{'type':'string','maxLength':128,'writeOnly':True},'antibot_token':antibot_token},['email','password']),public=True)
    endpoint('/auth/email/reset','post','requestPasswordReset',sent,obj({'email':email,'locale':S,'antibot_token':antibot_token},['email']),public=True)
    endpoint('/auth/email/reset/confirm','post','confirmPasswordReset',obj({'status':{'const':'password_reset'}},['status']),obj({**verification['properties'],'password':password},['challenge_id','code','password']),public=True)
    endpoint('/auth/password','post','changePassword',ref('Session'),obj({'current_password':{'type':'string','writeOnly':True},'password':password},['current_password','password']))
    endpoint('/auth/google/start','post','startGoogleAuth',obj({'authorization_url':S},['authorization_url']),obj({'intent':{'enum':['login','link']},'locale':S,'antibot_token':antibot_token}),public=True)
    endpoint('/auth/google/callback','get','completeGoogleAuth',S,public=True,code='302',description='Consumes one-use browser-bound OAuth state and redirects to the configured web app; no tokens are returned to the frontend.')
    endpoint('/me','get','getProfile',ref('User'))
    endpoint('/me','patch','updateProfile',ref('User'),obj({'locale':S,'mode':S,'time_zone':S,'preferences':{'type':'object'}}))
    endpoint('/me','delete','requestAccountDeletion',obj({'status':S}))
    endpoint('/catalog','get','getCatalog',obj({'features':arr(ref('Feature')),'draft':B,'release':S},['features']),public=True)
    endpoint('/plans','get','getPlans',obj({'plans':arr(ref('Plan')),'draft':B,'currency':{'const':'UZS'},'period_seconds':I,'checkout':obj({'automatic':{**B,'description':'Online payment through inPAY is on sale.'},'card':{**B,'description':'Card transfer is on sale.'}},['automatic','card'])},['plans','draft','currency','period_seconds','checkout']),public=True)
    endpoint('/usage','get','getUsage',ref('Usage'))
    read_status={'enum':['queued','reading','done','failed']}
    read_error={'type':['string','null'],'description':'Why a failed read failed: `cv_file_kind`, `cv_file_unreadable`, `generation_limit` (more pages than any CV is made from, failed as it is uploaded and never read), `source_extraction_failed`, `read_timeout`, `file_unavailable`, `reader_interrupted` or `reader_error`. A failed file is a file not read: the CV says so (`cv_unread`), or is `cv_file_unreadable` when nothing at all was read.'}
    models['CvUploadRead']=obj({'status':read_status,'ahead':I,'error':read_error},['status','ahead','error'])
    models['CvRead']=obj({'asset_id':UUID,'status':read_status,'ahead':{**I,'description':'Reads that finish before this one is read: 0 once it is being read.'},'pages':{**I,'description':'Pages with text, once read.'},'ocr_pages':{**I,'description':'Of them, pages read by OCR.'},'error':read_error},['asset_id','status','ahead','pages','ocr_pages','error'])
    upload={'allOf':[ref('Asset'),obj({'cv_read':{**ref('CvUploadRead'),'description':'Only for `purpose` `cv_source`: the file is queued for reading as it arrives, and this is how its read stands.'}})]}
    endpoint('/files/uploads','post','uploadFile',upload,code='201')
    paths['/files/uploads']['post']['requestBody']={'required':True,'content':{'multipart/form-data':{'schema':obj({'file':{'type':'string','format':'binary'},'password':{'type':'string','format':'password'},
        'purpose':{'type':'string','enum':['','cv_source','ai_source','ielts_essay'],'description':'`ielts_essay` for a photo, scan or file of an IELTS essay or question (JPG, PNG, WebP, PDF, .docx or .txt), read to text by `POST /ielts/essay-reads`; any other kind is `unsupported_file`. `cv_source` for a file a CV is made from (an old CV or a LinkedIn profile): a Word file with links in it (an email, a LinkedIn address) is then taken. Such a file is read for the CV and refused by every file tool. `ai_source` for a file an AI PDF or AI Slides of a category is made from (`attach` in `/studio/categories`): a PDF, a Word file (.docx, or an old .doc) or a text file (.txt), read for that draft and refused by every file tool; any other kind is `unsupported_file`.'}},['file'])}}}
    endpoint('/files/{id}','get','getFile',ref('Asset'))
    endpoint('/files/{id}','delete','deleteFile',ref('Asset'))
    endpoint('/secrets','post','createPasswordHandle',obj({'id':UUID,'expires_at':DT},['id','expires_at']),obj({'password':{'type':'string','format':'password','minLength':1,'maxLength':256}},['password']),code='201')
    endpoint('/quotes','post','createQuote',ref('Quote'),obj({'feature_id':S,'input_ids':arr(UUID),'parameters':{'type':'object'},'secret_id':UUID},['feature_id','input_ids']),code='201')
    endpoint('/jobs','post','submitJob',ref('Job'),obj({'quote_id':UUID,'deliver_to_chat':{**B,'description':'Send the result to the account\'s Telegram chat as well. A quote with `deliver` `chat` does so without asking.'}},['quote_id']),code='201',description='Returns 200 on identical retry, and for a send of a draft that already made this very file or is making it, with that job and with its file kept another 24 hours. Same key with changed quote returns 409, and so does a quote already sent under another key (`quote_already_submitted`). `telegram_link_required` (409) when the result is to go to a chat and the account has no Telegram; `send_limit` (429, retryable) when a draft has been sent too often. A failed black-out check is a job failed with `editor_check_failed`, `error.message_params.index` naming the change, and is not counted.')
    endpoint('/jobs','get','listJobs',obj({'results':arr(ref('Job')),'count':I},['results','count']))
    endpoint('/jobs/{id}','get','getJob',ref('Job'))
    endpoint('/jobs/{id}/cancel','post','cancelJob',ref('Job'),obj({}))
    endpoint('/jobs/{id}/rating','post','rateJob',ref('JobRating'),obj({'stars':{'type':'integer','minimum':1,'maximum':5},'comment':{'type':'string','maxLength':1000,'description':'What to improve; kept up to 1000 characters, replacing the last one. Only once there are stars.'},'dismiss':{**B,'description':'"Not now": the question is not asked again for this task.'}}),
             description='Rate the service that made this task\'s file, 1 to 5 stars, change the stars, add a comment, or put the question off. Any finished task with a file may be rated, asked or not. `job_not_rateable` (409) for one that is not; `invalid_request` for a comment or `dismiss` alone on a task with no rating.')
    for path,operation in [('/files/{id}/download','downloadFile'),('/artifacts/{id}/download','downloadArtifact')]:
        endpoint(path,'get',operation,S)
        paths[path]['get']['responses']['200']={'description':'Private file, attachment; no-store','content':{'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}}
    paths['/artifacts/{id}/download']['get']['parameters'].append({'name':'link','in':'query','schema':S,'description':'A link from `POST /artifacts/{id}/link`, in place of the session.'})
    download=paths['/files/{id}/download']['get']
    download['parameters'].append({'name':'Range','in':'header','schema':S,'description':'One byte range: `bytes=0-99`, `bytes=100-` or `bytes=-500`. Several ranges, anything ill-formed, or an `If-Range` header answer with the whole file and 200.'})
    download['responses']['200']['headers']={'Accept-Ranges':{'schema':{'const':'bytes'}}}
    download['responses']['206']={'description':'The asked part of the private file, attachment; no-store','headers':{'Accept-Ranges':{'schema':{'const':'bytes'}},'Content-Range':{'description':'`bytes first-last/size`','schema':S}},'content':{'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}}
    download['responses']['416']={'description':'The range starts past the end of the file: refused with `range_not_satisfiable`.','headers':{'Content-Range':{'description':'`bytes */size`','schema':S}},'content':{'application/json':{'schema':obj({'error':ref('Error')})}}}
    for path,operation in [('/files/{id}/preview','previewFile'),('/artifacts/{id}/preview','previewArtifact')]:
        endpoint(path,'get',operation,S)
        paths[path]['get']['parameters'].append({'name':'page','in':'query','schema':{'type':'integer','minimum':1,'default':1}})
        paths[path]['get']['responses']['200']={'description':'Private single-page PNG preview, no task charge','content':{'image/png':{'schema':{'type':'string','format':'binary'}}}}
        paths[path]['get']['responses']['202']={'description':'With the deck editor on, a page not drawn yet is being drawn: ask again. Refused with `lane_busy` (429, retryable) past the day\'s budget or with three tasks waiting.','content':{'application/json':{'schema':obj({'task_id':UUID},['task_id'])}}}
    extend_schema(models,endpoint,paths)
    ielts_schema(models,endpoint,paths)
    return {'openapi':'3.1.0','info':{'title':'DocMaster public API','version':'1.1.0','description':'Local development beta. Studio, editor, document jobs and billing (card transfer and inPAY) are covered. Staff operations are excluded. Live providers require server configuration.'},'servers':[{'url':'/api/v1'}],'paths':paths,'components':{'securitySchemes':{'customerSession':{'type':'apiKey','in':'cookie','name':'docmaster_session'}},'schemas':models}}

class Command(BaseCommand):
    help='Export immutable public OpenAPI 3.1 contract and checksum.'
    def handle(self,*args,**options):
        target=settings.BASE_DIR/'contracts'/'public.openapi.json'
        target.parent.mkdir(parents=True,exist_ok=True)
        payload=json.dumps(schema(),ensure_ascii=False,indent=2,sort_keys=True)+'\n'
        target.write_text(payload)
        checksum=hashlib.sha256(payload.encode()).hexdigest()
        target.with_suffix('.json.sha256').write_text(checksum+'  public.openapi.json\n')
        self.stdout.write(f'{target}: {checksum}')
