"""Validateurs fermés du benchmark. Aucun exec/eval de code généré."""
def validate_android_resources(source,desired=None):
    import re
    import xml.etree.ElementTree as ET
    if re.search(r'<!\s*(DOCTYPE|ENTITY)\b',source,re.I):return False,'Déclarations DTD et entités exclues de ce contrat XML fermé.'
    try:root=ET.fromstring(source)
    except ET.ParseError as exc:return False,'XML invalide : '+str(exc)
    if root.tag!='resources' or root.attrib or (root.text or '').strip():return False,'Racine resources simple attendue.'
    values={}
    for child in root:
        name=child.get('name')
        if name in values or set(child.attrib)!={'name'} or (child.tail or '').strip():return False,'Ressource dupliquée ou attribut inattendu.'
        if child.tag=='string' and len(child)==0:values[name]=child.text
        elif child.tag=='plurals' and name=='files_count':
            items={}
            if (child.text or '').strip():return False,'Texte hors item dans plurals.'
            for item in child:
                quantity=item.get('quantity')
                if item.tag!='item' or set(item.attrib)!={'quantity'} or quantity in items or len(item) or (item.tail or '').strip():return False,'Items du pluriel invalides.'
                items[quantity]=item.text
            values[name]=items
        else:return False,'Type de ressource ou balise hors contrat.'
    desired=desired or {'app_name':'Plume et Mots','hint':'Choisir un fichier','files_count':{'one':'%1$d fichier','other':'%1$d fichiers'}}
    return (True,'Ressources et placeholders conformes ; compilation Android non exécutée.') if values==desired else (False,'Préserver app_name et hint ; fournir uniquement files_count avec one/other et %1$d.')


def css_rules(source):
    """Parse le sous-ensemble CSS du scénario, y compris son bloc média."""
    import re
    source=re.sub(r'/\*.*?\*/',' ',source,flags=re.S)
    def parse(text):
        rules={};pos=0
        while text[pos:].strip():
            start=text.find('{',pos)
            if start<0:raise ValueError('Règle CSS sans bloc.')
            selector=text[pos:start].strip().replace("'light'",'"light"')
            if re.fullmatch(r'@media\s*\(\s*prefers-color-scheme\s*:\s*light\s*\)',selector):selector='@media(prefers-color-scheme:light)'
            if not selector or selector in rules:raise ValueError('Sélecteur absent ou dupliqué.')
            depth=1;end=start+1
            while end<len(text) and depth:
                if text[end]=='{':depth+=1
                elif text[end]=='}':depth-=1
                end+=1
            if depth:raise ValueError('Accolades CSS non équilibrées.')
            body=text[start+1:end-1]
            if selector.startswith('@media'):value=parse(body)
            else:
                if '{' in body or '}' in body:raise ValueError('Imbrication CSS non prise en charge.')
                value={}
                for declaration in body.split(';'):
                    if not declaration.strip():continue
                    if ':' not in declaration:raise ValueError('Déclaration CSS sans valeur.')
                    key,val=declaration.split(':',1);key=key.strip();val=' '.join(val.split())
                    val=re.sub(r'var\(\s*(--[A-Za-z_-]+)\s*\)',r'var(\1)',val)
                    val=re.sub(r'#[0-9a-fA-F]+',lambda m:m[0].lower(),val)
                    if key in value:raise ValueError('Déclaration CSS dupliquée.')
                    value[key]=val
            rules[selector]=value;pos=end
        return rules
    return parse(source)


def validate_theme_css(source,original):
    try:
        desired=css_rules(original);desired['body']['background']='var(--bg)'
        actual=css_rules(source)
    except ValueError as exc:return False,str(exc)
    return (True,'Contrat CSS satisfait pour thème explicite et préférence système ; aucun navigateur exécuté.') if actual==desired else (False,'body doit utiliser var(--bg), sans modifier les autres déclarations ni la priorité des thèmes.')


def validate_pagination(source, function="pages", arguments=("n","size"), cases=None, *, revision=2):
    """Interprète un sous-ensemble Python fini, sans exécuter le code du modèle."""
    import ast
    import operator
    class Returned(Exception):
        def __init__(self, value):
            self.value = value
    class ModelValueError(Exception):
        pass
    try:
        module = ast.parse(source)
    except SyntaxError as exc:
        return False, 'Syntaxe Python invalide: '+str(exc)
    body = [n for n in module.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))]
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise ValueError('Validation limitée à une fonction pages seule, sans code au niveau module.')
    fn = body[0]
    if fn.name != function or [a.arg for a in fn.args.args] != list(arguments) or fn.decorator_list or fn.args.defaults or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs or fn.args.posonlyargs:
        raise ValueError('API attendue: def pages(n, size), sans décorateur ni paramètres supplémentaires.')
    if sum(1 for _ in ast.walk(module)) > 200:
        raise ValueError('Programme trop complexe pour le validateur limité.')
    arithmetic = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.FloorDiv:operator.floordiv, ast.Mod:operator.mod, ast.Div:operator.truediv}
    comparisons = {ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge,ast.Eq:operator.eq,ast.NotEq:operator.ne}
    def evaluate(node, env):
        if isinstance(node,ast.Constant) and isinstance(node.value,(int,float,bool)):
            if isinstance(node.value,(int,float)) and abs(node.value)>1000000:
                raise ValueError('Constante hors limites du validateur.')
            return node.value
        if isinstance(node,ast.Name) and node.id in env:
            return env[node.id]
        if isinstance(node,ast.BinOp) and type(node.op) in arithmetic:
            left,right=evaluate(node.left,env),evaluate(node.right,env)
            if not isinstance(left,(int,float)) or not isinstance(right,(int,float)):
                raise ValueError('Arithmétique numérique uniquement.')
            result = arithmetic[type(node.op)](left,right)
            if not isinstance(result,(int,float)) or abs(result)>1e12:
                raise ValueError('Résultat arithmétique hors limites.')
            return result
        if isinstance(node,ast.BoolOp) and isinstance(node.op,(ast.And,ast.Or)):
            for n in node.values:
                value=evaluate(n,env)
                if bool(value)==isinstance(node.op,ast.Or):break
            # Python returns the selected operand, not its truth value.
            return value if revision>=2 else bool(value)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd,ast.Not)):
            value=evaluate(node.operand,env)
            return -value if isinstance(node.op,ast.USub) else +value if isinstance(node.op,ast.UAdd) else not value
        if isinstance(node,ast.Compare):
            lhs=evaluate(node.left,env)
            for op,rhs_node in zip(node.ops,node.comparators):
                rhs=evaluate(rhs_node,env)
                if type(op) not in comparisons:
                    raise ValueError('Comparaison non prise en charge.')
                if not comparisons[type(op)](lhs,rhs):
                    return False
                lhs=rhs
            return True
        if isinstance(node,ast.IfExp):
            return evaluate(node.body if evaluate(node.test,env) else node.orelse,env)
        raise ValueError('Construction non prise en charge: '+type(node).__name__+'. Le validateur accepte les opérations arithmétiques, if, return, affectations locales et raise ValueError.')
    def execute_nodes(nodes,env):
        for node in nodes:
            if isinstance(node,ast.Return):
                raise Returned(evaluate(node.value,env))
            if isinstance(node,ast.If):
                execute_nodes(node.body if evaluate(node.test,env) else node.orelse,env)
            elif isinstance(node,ast.Raise):
                exc=node.exc
                valid = isinstance(exc,ast.Name) and exc.id=='ValueError'
                if isinstance(exc,ast.Call) and isinstance(exc.func,ast.Name) and exc.func.id=='ValueError' and not exc.keywords and len(exc.args)<=1:
                    valid = not exc.args or (isinstance(exc.args[0],ast.Constant) and isinstance(exc.args[0].value,str))
                if not valid or node.cause is not None:
                    raise ValueError('Seul raise ValueError (avec message constant facultatif) est autorisé.')
                raise ModelValueError()
            elif isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                env[node.targets[0].id]=evaluate(node.value,env)
            elif isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str):
                pass
            elif not isinstance(node,(ast.If,ast.Return)):
                raise ValueError('Instruction non prise en charge: '+type(node).__name__)
    inputs=cases if cases is not None else [(n,size) for n in range(101) for size in range(1,18)]+[(-1,5),(10,0),(10,-1),(-4,-2)]
    for entry in inputs:
        n,size=entry[:2]
        invalid=(entry[2] is None) if cases is not None else n<0 or size<=0
        expected=entry[2] if cases is not None else (n+size-1)//size if not invalid else None
        try:
            execute_nodes(fn.body,dict(zip(arguments,(n,size))))
            return False, f'La fonction ne retourne rien pour pages({n}, {size}).'
        except Returned as value:
            if invalid or type(value.value) is not int or value.value != expected:
                return False, f'Résultat incorrect pour pages({n}, {size}).'
        except ModelValueError:
            if not invalid:
                return False, f'ValueError inattendue pour pages({n}, {size}).'
        except (ZeroDivisionError,TypeError,OverflowError):
            return False, f'Erreur de calcul pour pages({n}, {size}).'
    return True, '1 721 cas comportementaux réussis, via interprétation AST limitée.' if cases is None else f'{len(cases)} cas comportementaux réussis, via interprétation AST limitée.'



def validate_android_project(files,original):
    import re
    import xml.etree.ElementTree as ET
    paths=['/repo/AndroidManifest.xml','/repo/res/xml/file_paths.xml']
    ns='{http://schemas.android.com/apk/res/android}'
    def parse(text):
        if re.search(r'<!\s*(DOCTYPE|ENTITY)\b',text,re.I):raise ValueError('DTD/entités interdites.')
        return ET.fromstring(text)
    def tree(node):
        return (node.tag,sorted(node.attrib.items()),(node.text or '').strip(),[(tree(c),(c.tail or '').strip()) for c in node])
    try:
        manifest=parse(files[paths[0]]);desired=parse(original[paths[0]])
        provider=desired.find('application/provider');provider.set(ns+'exported','false');provider.set(ns+'grantUriPermissions','true')
        if tree(manifest)!=tree(desired):return False,'Provider non sécurisé ou éléments hors périmètre modifiés.'
        resources=parse(files[paths[1]])
        expected=parse('<paths><cache-path name="reports" path="reports/"/></paths>')
        if tree(resources)!=tree(expected):return False,'Exposer uniquement cache reports/, sans racine globale ni autre chemin.'
        return True,'Contrat XML entre manifest et chemins satisfait ; aucune compilation Android.'
    except (ET.ParseError,ValueError) as exc:return False,str(exc)


def validate_migration(source, *, revision=2):
    """SQL autorisé limité, exécuté seulement dans des bases jetables en mémoire."""
    import sqlite3
    import re
    # Pas de fonctions SQL fournies par le candidat ; les fonctions internes ALTER restent autorisées.
    if len(source)>20000:return False,'Migration trop volumineuse.'
    clean=re.sub(r'/\*.*?\*/|--[^\n]*',' ',source,flags=re.S)
    if any(name.lower() not in ['check','in'] for name in re.findall(r'([A-Za-z_][A-Za-z_0-9]*)\s*\(',clean)):
        return False,'Expressions de fonction hors contrat.'
    # SQLite 3.55 invokes sqlite_fail internally when preparing ALTER TABLE.
    # Do not let the candidate name that internal function (even if quoted).
    if re.search(r'\bsqlite_fail\b',source,re.I):return False,'Expressions de fonction hors contrat.'
    # Une seule ALTER TABLE + version ; aucune instruction de contrôle de transaction.
    if revision>=2:
        # Split only at SQLite statement boundaries. Never execute
        # a rewritten SQL string or pass model input to executescript.
        statements=[]
        start=0
        for end in re.finditer(';',source):
            part=source[start:end.end()]
            if sqlite3.complete_statement(part):
                statements.append(part)
                start=end.end()
                if len(statements)>2:break
        tail=source[start:]
        if re.sub(r'/\*.*?\*/|--[^\n]*',' ',tail,flags=re.S).strip():
            statements.append(tail)
    else:
        statements=[s.strip() for s in source.split(';') if s.strip()]
    if len(statements)!=2:return False,'Deux instructions attendues : ALTER TABLE puis PRAGMA user_version=2 ; sans contrôle de transaction.'
    for rows in [[],[(1,"L’été",),(3,"O'Brien",),(8,'',)]]:
        db=sqlite3.connect(':memory:')
        try:
            db.executescript('CREATE TABLE drafts(id INTEGER PRIMARY KEY,title TEXT NOT NULL); CREATE INDEX idx_drafts_title ON drafts(title); PRAGMA user_version=1;')
            db.executemany('INSERT INTO drafts VALUES(?,?)',rows);db.commit()
            allowed={sqlite3.SQLITE_ALTER_TABLE,sqlite3.SQLITE_READ,sqlite3.SQLITE_SELECT,sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_FUNCTION}
            def authorize(action,a,b,dbname,trigger):
                if action==sqlite3.SQLITE_PRAGMA:return sqlite3.SQLITE_OK if (a=='user_version' and b=='2') or (a=='quick_check' and b=='drafts') else sqlite3.SQLITE_DENY
                if action==sqlite3.SQLITE_ALTER_TABLE:return sqlite3.SQLITE_OK if a=='main' and b=='drafts' else sqlite3.SQLITE_DENY
                if action==sqlite3.SQLITE_UPDATE:return sqlite3.SQLITE_OK if a=='sqlite_master' else sqlite3.SQLITE_DENY
                if action==sqlite3.SQLITE_FUNCTION:return sqlite3.SQLITE_OK if (b or a) in ['printf','substr','length','glob','sqlite_fail'] else sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY
            db.execute('BEGIN');db.set_authorizer(authorize)
            db.set_progress_handler(lambda:1,20000)
            for statement in statements:db.execute(statement)
            db.set_authorizer(None);db.set_progress_handler(None,0)
            if db.execute('PRAGMA user_version').fetchone()[0]!=2:return False,'Version attendue : 2.'
            if db.execute('SELECT id,title,archived FROM drafts ORDER BY id').fetchall()!=[(a,b,0) for a,b in rows]:return False,'Données existantes perdues ou altérées.'
            columns=db.execute('PRAGMA table_info(drafts)').fetchall()
            if [c[1] for c in columns]!=['id','title','archived'] or columns[2][2].upper()!='INTEGER' or columns[2][3]!=1:return False,'Colonne archived INTEGER NOT NULL attendue.'
            if not db.execute("SELECT name FROM sqlite_master WHERE type='index' AND name='idx_drafts_title'").fetchone():return False,'Index existant à préserver.'
            db.execute("INSERT INTO drafts(id,title) VALUES(100,'nouveau')")
            if db.execute('SELECT archived FROM drafts WHERE id=100').fetchone()[0]!=0:return False,'Défaut archived=0 absent.'
            for value in ([None,2,-1,0.5,3,'invalid'] if revision>=2 else [None,2,-1]):
                try:db.execute('INSERT INTO drafts VALUES(101,?,?)',('invalide',value))
                except sqlite3.IntegrityError:pass
                else:return False,'Contrainte archived : NULL et valeurs hors 0/1 doivent être refusés.'
            db.execute("INSERT INTO drafts VALUES(102,'valide',1)")
        except sqlite3.Error as exc:return False,'Migration rejetée : '+str(exc)
        finally:db.close()
    return True,'Migration vérifiée sur bases mémoire vide et peuplée : données, index, défaut, contraintes et version ; aucune base utilisateur.'


def validate_retry(source, *, revision=2):
    cases=[]
    for attempt in range(-2,12):
        for header in [-3,-2,-1,0,1,2,15,29,30,31,60,300]:
            value=None if attempt<0 or header<-1 else -1 if attempt>=4 else min(header,30) if header>=0 else (attempt+1)*(attempt+1)
            cases.append((attempt,header,value))
    return validate_pagination(source,'delay',('attempt','retry_after'),cases,revision=revision)
