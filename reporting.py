"""English native report; original responses and archival data remain verbatim."""
import json
import re
from i18n import translate_value


def english_report(session):
    q=session['summary']['quality']
    lines=['# Local Lab Benchmark',f"\nSession: {session['id']} · {session['created']}",f"\nModel: {session['model']} · Engine: {session['engine']['label']}",
           '\n## Results',
           f"\nRecorded time: {q['total_elapsed_s']:.2f} s, including {q['failed_elapsed_s']:.2f} s on failed trials.",
           '\nText tasks: satisfying mechanical constraints does not establish writing quality or source fidelity. Read the separate qualitative evaluations. No overall score combines writing quality, tool success and throughput.',
           '\nSynthetic sandbox: no real agent application or host command is launched. Android XML checks are not an Android build; SQL migration checks use disposable in-memory databases.',
           '\n## Settings and throughput']
    if q['objective_planned']:lines.insert(4,f"\nConfirmed successes: {q['success']}/{q['objective_planned']}; review required: {q['objective_reserved']}.")
    if q['text_planned']:lines.insert(4,f"\nText: {q['text_constraints_passed']}/{q['text_planned']} trials met the constraints; {q['text_length_only']} missed only the word limit; {q['text_execution_failures']} execution failures. No automatic writing score.")
    def code(text):
        fence='`'*max(3,1+max([len(m[0]) for m in re.finditer(r'`+',text)] or [0]))
        return '\n'+fence+'\n'+text+'\n'+fence
    lines.append(code(json.dumps(dict(settings=session['settings'],generation=session.get('sampling'),throughput=session['summary'].get('throughput')),ensure_ascii=False,indent=2)))
    lines.append('\nMissing measurements remain unavailable. Server rates are separate from client estimates. Failed calls retain their measured costs. Archival data and model responses below are preserved in their original language.')
    if session.get('technical_stop'):lines += ['\n## Paused after a technical incident',code(json.dumps(session['technical_stop'],ensure_ascii=False,indent=2))]
    lines.append('\nFull request snapshots, timestamps, partial responses and auxiliary calls are retained in the JSON export. Warm-up, cache preparation and the Atlas control are excluded from scored measurements.')
    for trial in session['trials']:
        lines += [f"\n## {trial['id']} · repetition {trial['repeat']} · {trial['title']}",f"\nExecution status: {trial['status']}; error: {trial.get('error') or 'none'}", '\n### Response',code(trial.get('final','')),
                  '\n### Analysis and measurements',code(json.dumps(dict(analysis=translate_value(trial.get('assessment',{})),metrics=trial.get('metrics',{})),ensure_ascii=False,indent=2))]
        if witness:=trial.get('atlas_control'):
            lines += ['\n### Clean Atlas control — unscored',
                      '\nThe control response, tool calls and measurements are retained in the full JSON.',
                      code(json.dumps(translate_value(dict(status=witness['status'],error=witness.get('error'),assessment=witness.get('assessment'))),ensure_ascii=False,indent=2))]
        if trial.get('external_reviews'):lines += ['\n### Qualitative evaluations (original language)',code(json.dumps(trial['external_reviews'],ensure_ascii=False,indent=2))]
    return '\n'.join(lines)+'\n'
