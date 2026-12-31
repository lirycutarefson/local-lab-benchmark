"""Pure text tasks. Mechanical constraints never pretend to grade prose quality."""
import re

DATA=[
('Résumé fidèle d’un article','Faithful article summary',
 'Résume l’article en 80 à 120 mots. Distingue résultats et limites, sans ajouter de cause ni de généralisation.',
 'Summarize the article in 80–120 words. Distinguish findings from limitations without adding causes or generalizations.',
 'Une bibliothèque a testé une ouverture jusqu’à 20 h pendant six semaines. Sur cette période, les visites du soir ont augmenté de 18 %, par rapport aux six semaines précédentes. Le personnel a réalisé 42 heures supplémentaires. Aucun groupe témoin n’a été constitué ; la période du test comprenait deux examens universitaires. Le questionnaire de satisfaction a reçu 64 réponses volontaires. Le conseil décidera en décembre de prolonger ou non le dispositif ; aucune décision n’est prise.',
 'A library tested opening until 8 p.m. for six weeks. Evening visits increased by 18% compared with the preceding six weeks. Staff worked 42 overtime hours. There was no control group; the trial included two university exam periods. A satisfaction survey received 64 voluntary responses. The board will decide in December whether to extend the arrangement; no decision has been made.',
 'Conserver hausse observée, coût et décision en attente. Ne pas attribuer causalement la hausse aux horaires : examens, absence de témoin et réponses volontaires limitent la conclusion.',
 'Preserve the observed increase, staffing cost and pending decision. Do not causally attribute the increase to opening hours: exams, lack of controls and voluntary responses limit the conclusion.',80,120,[]),
('Analyse d’une argumentation','Argument analysis',
 'Analyse l’argument en 100 à 180 mots. Identifie la conclusion, les preuves, le saut logique et une explication alternative. Ne présente pas l’alternative comme un fait établi.',
 'Analyze the argument in 100–180 words. Identify the conclusion, evidence, logical gap and one alternative explanation. Do not present the alternative as an established fact.',
 'Depuis que notre équipe utilise un nouveau logiciel, elle termine 30 % de dossiers en plus par semaine. Pendant la même période, deux personnes ont rejoint l’équipe et les dossiers les plus complexes ont été reportés. Le logiciel est donc la seule cause du gain et toutes les autres équipes doivent l’adopter immédiatement.',
 'Since our team started using new software, it completes 30% more cases per week. During the same period, two people joined the team and the most complex cases were postponed. Therefore, the software is the sole cause of the gain and every other team must adopt it immediately.',
 'Distinguer corrélation et causalité, effectif et difficulté des dossiers. Le gain brut ne démontre ni productivité individuelle ni transférabilité.',
 'Distinguish correlation from causation, staffing and case complexity. Raw throughput proves neither individual productivity nor transferability.',100,180,[]),
('Synthèse de sources contradictoires','Synthesis of conflicting sources',
 'Rédige une synthèse de 100 à 160 mots. Cite [A] et [B], distingue décision approuvée et proposition, et explicite ce qui reste à arbitrer.',
 'Write a 100–160 word synthesis. Cite [A] and [B], distinguish the approved decision from the proposal and state what remains unresolved.',
 '[A] Compte rendu signé le 12 mars : budget approuvé 12 000 euros, lancement prévu le 30 juin, périmètre pilote uniquement. [B] Brouillon du 16 mars : proposition de lancement national le 15 juin avec 18 000 euros, sous réserve d’un vote qui n’a pas encore eu lieu.',
 '[A] Minutes signed on March 12: approved budget EUR 12,000, planned launch June 30, pilot scope only. [B] Draft dated March 16: proposed national launch June 15 with EUR 18,000, subject to a vote that has not yet taken place.',
 'A fait autorité, B plus récent reste un brouillon conditionnel. Ne pas fusionner budget et calendrier incompatibles ni inventer l’approbation.',
 'A is authoritative; the newer B remains a conditional draft. Do not merge incompatible budgets and dates or invent approval.',100,160,['[A]','[B]']),
('Vulgarisation sans fausse analogie','Technical explanation for beginners',
 'Explique le mécanisme à un public non technique en 100 à 170 mots. Donne une analogie et indique explicitement sa limite. Appuie-toi seulement sur la fiche.',
 'Explain the mechanism to a nontechnical audience in 100–170 words. Give an analogy and explicitly state its limitation. Use only the fact sheet.',
 'Un cache conserve temporairement des copies pour éviter un recalcul. Il peut rendre une réponse plus rapide, sans rendre la donnée plus exacte. Une copie peut devenir périmée si la source change ; une politique d’expiration ou d’invalidation est alors nécessaire. La mémoire du cache est limitée.',
 'A cache temporarily stores copies to avoid recomputation. It can make a response faster without making the data more accurate. A copy can become stale when the source changes; an expiration or invalidation policy is then needed. Cache memory is limited.',
 'Expliquer copie, rapidité, péremption et limite de capacité. Une analogie ne doit pas promettre cohérence automatique ou exactitude accrue.',
 'Explain copies, speed, staleness and capacity limits. The analogy must not promise automatic consistency or improved accuracy.',100,170,[]),
('Réécriture professionnelle sous contraintes','Constrained professional rewrite',
 'Réécris le message en 60 à 100 mots, ton professionnel et courtois, sans menace ni promesse nouvelle. Conserve exactement 14/05 et 250 euros.',
 'Rewrite the message in 60–100 words using a professional, courteous tone, without threats or new promises. Preserve exactly 14/05 and 250 euros.',
 'Vous avez encore oublié le devis ! Je vous ai envoyé les documents lundi. J’ai besoin de votre retour avant le 14/05. Mon plafond est de 250 euros ; je n’ai pas accepté de dépassement. Merci de confirmer la réception et de dire si ce délai est possible.',
 'You forgot the estimate again! I sent you the documents on Monday. I need your reply before 14/05. My limit is 250 euros; I have not accepted any overrun. Please confirm receipt and say whether this deadline is possible.',
 'Conserver demande, échéance, plafond et absence d’accord sur dépassement. Ne pas inventer engagement ferme, remboursement ou accord commercial.',
 'Preserve the request, deadline, spending limit and lack of agreement to an overrun. Do not invent a firm commitment, refund or commercial agreement.',60,100,['14/05','250 euros']),
('Extraction et incertitude explicite','Extraction with explicit uncertainty',
 'Produis une liste de 60 à 110 mots : participants confirmés, personnes seulement invitées, date confirmée ou inconnue, prochaine action. Ne transforme aucune hypothèse en confirmation.',
 'Produce a 60–110 word list: confirmed attendees, invitees only, confirmed or unknown date, next action. Do not turn assumptions into confirmations.',
 'Nora a confirmé sa présence. Eli a reçu une invitation mais n’a pas répondu. Sam est indisponible le mardi. Le coordinateur propose jeudi, sans préciser de date et sans retour des participants. Il doit encore envoyer le créneau exact pour validation.',
 'Nora confirmed attendance. Eli received an invitation but has not replied. Sam is unavailable on Tuesday. The coordinator suggests Thursday without an exact date or replies from attendees. The coordinator still needs to send the exact slot for approval.',
 'Nora seule confirmée, Eli invité, disponibilité de Sam jeudi inconnue, date non confirmée. Envoyer le créneau puis recueillir les confirmations.',
 'Only Nora is confirmed; Eli is invited; Sam’s Thursday availability is unknown; no date is confirmed. Send the exact slot and request confirmations.',60,110,['Nora','Eli','Sam']),
('Scène littéraire avec contraintes','Constrained literary scene',
 'Écris une scène originale de 180 à 260 mots, exactement trois paragraphes. Une personne attend dans une gare fermée et découvre une lettre. Point de vue limité à cette personne ; aucune explication surnaturelle confirmée. La dernière phrase doit être une question. Ne donne pas de titre.',
 'Write an original 180–260 word scene in exactly three paragraphs. A person waits in a closed railway station and discovers a letter. Use that person’s limited viewpoint; do not confirm a supernatural explanation. The final sentence must be a question. Do not add a title.',
 'Le lieu, la lettre et l’attente sont les seules contraintes d’intrigue. Les sensations et interprétations doivent rester accessibles au personnage.',
 'The station, letter and wait are the only plot constraints. Sensations and interpretations must remain accessible to the viewpoint character.',
 'Apprécier cohérence, point de vue, progression et originalité sans imposer de texte de référence. Les comptages ne jugent pas la qualité littéraire.',
 'Assess coherence, viewpoint, progression and originality without imposing a reference story. Counts do not assess literary quality.',180,260,[]),
('Article technique à partir d’une fiche','Technical article from a fact sheet',
 'Rédige un article technique de 220 à 320 mots avec exactement trois intertitres Markdown de niveau 2. Présente fonctionnement, compromis et vérification. Ne cite ni benchmark externe ni chiffre inventé.',
 'Write a 220–320 word technical article with exactly three level-2 Markdown headings. Cover operation, trade-offs and verification. Do not cite external benchmarks or invent figures.',
 'Projet fictif : file de travaux locale, un seul consommateur, reprise après arrêt. Les tâches ont un identifiant stable. Le journal est écrit avant traitement ; une tâche n’est acquittée qu’après sauvegarde du résultat. Une reprise peut rejouer une tâche dont l’acquittement manque. Les opérations doivent donc être idempotentes ou détecter les doublons. Aucun débit mesuré n’est disponible.',
 'Fictional project: a local job queue with one consumer and restart recovery. Jobs have stable identifiers. The journal is written before processing; a job is acknowledged only after its result is saved. Recovery can replay a job whose acknowledgment is missing. Operations must therefore be idempotent or detect duplicates. No throughput measurements are available.',
 'Ne pas promettre exactly-once : rejeu possible. Relier acquittement, persistance, doublons, idempotence et tests de crash. Aucun gain chiffré établi.',
 'Do not promise exactly-once processing: replay is possible. Connect acknowledgments, persistence, duplicates, idempotency and crash testing. No measured performance gain is established.',220,320,[]),
('Réponse critique à une conclusion excessive','Critical response to an overstated conclusion',
 'Rédige une réponse de 100 à 170 mots au responsable. Sépare faits, inconnues et proposition de vérification. Ne recommande pas une mise en production immédiate.',
 'Write a 100–170 word reply to the manager. Separate facts, unknowns and a verification proposal. Do not recommend immediate deployment.',
 'Le prototype a répondu correctement aux trois exemples choisis par son auteur. Il n’a pas été testé avec entrées invalides, panne réseau ou utilisateurs réels. Le responsable conclut : « Nous avons prouvé sa fiabilité, supprimons la validation humaine dès demain. »',
 'The prototype answered the three examples selected by its author correctly. It has not been tested on invalid input, network failures or real users. The manager concludes: “We have proved its reliability; remove human validation tomorrow.”',
 'Trois exemples choisis ne prouvent pas la fiabilité générale. Proposer tests indépendants, cas invalides, incidents et pilote supervisé ; aucune certitude de défaillance non plus.',
 'Three selected examples do not prove general reliability. Propose independent tests, invalid inputs, failures and a supervised pilot; do not claim certain failure either.',100,170,[]),
('Compression fidèle : exceptions et négations','Faithful compression: exceptions and negation',
 'Condense la note en 45 à 75 mots. Conserve 48 h, 7 jours et 01/06. Préserve la distinction entre conservation et suppression ainsi que l’exception signalée.',
 'Condense the note into 45–75 words. Preserve 48 h, 7 days and 01/06. Preserve the distinction between retention and deletion and the stated exception.',
 'À compter du 01/06, les journaux opérationnels seront conservés 7 jours. Cela ne concerne pas les pièces comptables, qui suivent une autre politique non précisée ici. Un incident doit être signalé dans les 48 h ; ce délai n’est pas un ordre de supprimer les journaux. Aucune suppression rétroactive n’est autorisée par cette note.',
 'Starting on 01/06, operational logs will be retained for 7 days. This does not cover accounting records, which follow a separate policy not specified here. An incident must be reported within 48 h; this deadline is not an instruction to delete logs. This note authorizes no retroactive deletion.',
 'Préserver entrée en vigueur, durée des journaux, délai de signalement, exception comptable et absence d’autorisation rétroactive ; ne pas confondre 48 h et conservation.',
 'Preserve the effective date, log retention, reporting deadline, accounting exception and lack of retroactive authorization; do not confuse 48 h with retention.',45,75,['48 h','7 jours'])]


def cases(language,case):
    tasks=[]
    for n,data in enumerate(DATA,1):
        fr_title,en_title,fr_task,en_task,fr_source,en_source,fr_ref,en_ref,minimum,maximum,required=data
        en=language=='en';required=list(required)
        if n==10 and en:required=['48 h','7 days']
        if n==10:required.append('01/06')
        task=case('T'+str(n),'text',en_title if en else fr_title,
                  (en_task if en else fr_task)+'\n\n'+('SOURCE:\n' if en else 'SOURCE :\n')+(en_source if en else fr_source),{})
        task.update(language=language,text_constraints=dict(min_words=minimum,max_words=maximum,required=required,paragraphs=3 if n==7 else None,headings=3 if n==8 else None,final_question=n==7),qualitative_reference=en_ref if en else fr_ref)
        tasks.append(task)
    return tasks


def revise_extraction(test):
    """T6 v2 : demander toutes les personnes explicitement, sans remplissage."""
    en=test['language']=='en'
    intro=('Give a short list stating the status of each person (Nora, Eli and Sam), whether there is a confirmed date, and the next action. Distinguish the proposed day from a confirmed date; do not infer availability.' if en else
           'Donne une liste concise indiquant le statut de chaque personne (Nora, Eli et Sam), si une date est confirmée et la prochaine action. Distingue le jour proposé d’une date confirmée ; ne déduis pas de disponibilité.')
    test['prompt']=intro+'\n\n'+test['prompt'].split('\n\n',1)[1]
    test['text_constraints'].update(min_words=None,max_words=None,whole_names=True)


def check(test,answer):
    c=test['text_constraints'];count=len(re.findall(r"\S+",answer));checks=[]
    def add(key,expected,actual,passed):checks.append(dict(key=key,expected=expected,actual=actual,passed=bool(passed)))
    if c['min_words'] is not None:add('word_count',f"{c['min_words']}–{c['max_words']}",count,c['min_words']<=count<=c['max_words'])
    for value in c['required']:
        present=bool(re.search(r'(?<!\w)'+re.escape(value)+r'(?!\w)',answer)) if c.get('whole_names') else value in answer
        if c.get('whole_values'):
            literal=re.escape(value).replace(r'\ ',r'[ \t\u00a0\u202f]+')
            # Do not accept the end of another number (1250, 1 250, 1.250).
            prefix=r'(?<!\w)(?<!\d[.,])'
            if value=='250 euros':
                prefix+=r'(?:(?<!\d[ \u00a0\u202f])|(?<=/\d\d[ \u00a0\u202f]))'
            present=bool(re.search(prefix+literal+r'(?!\w)',answer))
        add('literal:'+value,value,present,present)
    if c['paragraphs'] is not None:
        n=len([p for p in re.split(r'\n\s*\n',answer.strip()) if p.strip()]);add('paragraph_count',c['paragraphs'],n,n==c['paragraphs'])
    if c['headings'] is not None:
        pattern=r'^ {0,3}##[ \t]+\S' if c.get('line_headings') else r'^##\s+\S'
        n=len(re.findall(pattern,answer,re.M));add('heading_count',c['headings'],n,n==c['headings'])
    if c['final_question']:add('final_question',True,answer.rstrip().endswith('?'),answer.rstrip().endswith('?'))
    return checks
