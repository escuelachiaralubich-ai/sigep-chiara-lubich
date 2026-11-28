import streamlit as st, pandas as pd, psycopg, base64, json, hashlib, secrets, io, os, re
from docx import Document
from datetime import datetime
st.set_page_config(page_title='SIGEP | Chiara Lubich',layout='wide')
db=psycopg.connect(os.environ['DATABASE_URL'],autocommit=True)
db.execute('CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,data TEXT,PRIMARY KEY(kind,id))')
db.execute('CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY,salt TEXT,hash TEXT,role TEXT,teacher TEXT)')
def get(k): return [json.loads(x[0]) for x in db.execute('SELECT data FROM records WHERE kind=%s',(k,))]
def put(k,i,d): db.execute('INSERT INTO records VALUES(%s,%s,%s) ON CONFLICT(kind,id) DO UPDATE SET data=EXCLUDED.data',(k,str(i),json.dumps(d,ensure_ascii=False)))
def pw(p,s): return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),600000).hex()
def account(e,p,r,t):
 s=secrets.token_hex(16);db.execute('INSERT INTO users VALUES(%s,%s,%s,%s,%s)',(e.lower(),s,pw(p,s),r,t));db.commit()
def audit(action,ref): put('audit',secrets.token_hex(12),dict(fecha=datetime.now().isoformat(timespec='seconds'),usuario=st.session_state.email,accion=action,referencia=ref))
st.title('SIGEP · Escuela Chiara Lubich');st.caption('Gestión pedagógica 2027–2030')
if not db.execute('SELECT 1 FROM users').fetchone():
 e=os.environ.get('ADMIN_EMAIL','');p=os.environ.get('ADMIN_PASSWORD','')
 if '@' not in e or len(p)<16: st.error('Configurar administrador mediante variables privadas del servidor.');st.stop()
 s=secrets.token_hex(16);db.execute('INSERT INTO users VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(e.lower(),s,pw(p,s),'Dirección',''))
if 'email' not in st.session_state:
 with st.form('login'):
  e=st.text_input('Correo');p=st.text_input('Contraseña',type='password');ok=st.form_submit_button('Ingresar')
  if ok:
   u=db.execute('SELECT salt,hash,role,teacher FROM users WHERE email=%s',(e.lower(),)).fetchone()
   if u and secrets.compare_digest(pw(p,u[0]),u[1]): st.session_state.update(email=e.lower(),role=u[2],teacher=u[3]);st.rerun()
   else: st.error('Credenciales incorrectas')
 st.stop()
admin=st.session_state.role=='Dirección'
if st.sidebar.button('Cerrar sesión'): st.session_state.clear();st.rerun()
st.sidebar.write(st.session_state.email)
menu=st.sidebar.radio('Módulos',(['Configuración','Tablero','Auditoría'] if admin else [])+['Diagnóstico','Planificación','Seguimiento'])
if menu=='Configuración':
 for k,fields,key in [('Docentes','id_docente apellido nombre cuil correo titulo fecha_titulo rol','id_docente'),('Asignaciones','id_asignacion id_docente asignatura nivel curso dia hora_inicio hora_fin','id_asignacion'),('Alumnos','dni apellido nombre nivel curso','dni')]:
  f=st.file_uploader('Importar '+k,type=['xlsx'],key=k)
  if f and st.button('Validar e importar '+k):
   try:
    df=pd.read_excel(f,sheet_name=k,dtype=str).fillna('');assert set(fields.split())<=set(df.columns),'Columnas faltantes';assert df[key].str.strip().ne('').all() and not df[key].duplicated().any(),'IDs vacíos o repetidos'
    if k=='Asignaciones': assert set(df.id_docente)<=set(x['id_docente'] for x in get('Docentes')),'Docente inexistente'
    for d in df[fields.split()].to_dict('records'): put(k,d[key],d)
    audit('Importación',k);st.success(f'{len(df)} registros')
   except Exception as ex: st.error(str(ex))
  st.dataframe(get(k))
 with st.form('accounts'):
  teachers=get('Docentes');t=st.selectbox('Docente',[x['id_docente'] for x in teachers]);p=st.text_input('Contraseña inicial segura',type='password');ok=st.form_submit_button('Habilitar cuenta')
  if ok and t and len(p)>=12:
   try: account(next(x['correo'] for x in teachers if x['id_docente']==t),p,'Docente',t);audit('Cuenta creada',t);st.success('Cuenta habilitada')
   except psycopg.IntegrityError: st.error('Correo ya registrado')
 st.stop()
assign=[x for x in get('Asignaciones') if admin or x['id_docente']==st.session_state.teacher]
if menu=='Auditoría': st.dataframe(get('audit'));st.stop()
criteria=['Comprensión disciplinar','Lectura y vocabulario','Escritura y oralidad','Atención y autorregulación','Pensamiento crítico','Participación y colaboración','Procedimientos disciplinares']
def roster(a): return [x for x in get('Alumnos') if x['nivel']==a['nivel'] and x['curso']==a['curso']]
def status(a):
 r=roster(a);ds={x['dni'] for x in get('diag') if x['asignacion']==a['id_asignacion']};n=len({x['dni'] for x in r}&ds);return n,len(r)
if menu=='Tablero':
 rows=[]
 for a in assign:
  i=a['id_asignacion'];n,total=status(a);plans=[x for x in get('plan') if x['asignacion']==i];latest=sorted(plans,key=lambda x:x['fecha'])[-1] if plans else {};rows.append(dict(**a,diagnostico=f'{n}/{total}',planificacion=latest.get('estado','Pendiente'),versiones=len(plans),modificaciones=max(0,len(plans)-1)))
 df=pd.DataFrame(rows);st.dataframe(df);st.download_button('Exportar reporte CSV',df.to_csv(index=False).encode('utf-8-sig'),'reporte.csv');st.stop()
if not assign: st.info('No hay asignaciones habilitadas.');st.stop()
a=st.selectbox('Asignación',assign,format_func=lambda x:f"{x['nivel']} · {x['curso']} · {x['asignatura']} · {x['id_docente']}");i=a['id_asignacion'];r=roster(a);n,total=status(a);st.metric('Diagnóstico completo',f'{n}/{total}')
if menu=='Diagnóstico':
 if not r: st.warning('Importar alumnos del curso.');st.stop()
 student=st.selectbox('Alumno',r,format_func=lambda x:x['apellido']+', '+x['nombre']);key=i+'|'+student['dni'];old=next((x for x in get('diag') if x['id']==key),{})
 st.caption('1 Inicial · 2 En desarrollo · 3 Logrado con apoyos previstos · 4 Profundizado. Los apoyos no reducen el logro.')
 with st.form('diag'):
  scores={c:st.selectbox(c,[0,1,2,3,4],index=old.get('rubrica',{}).get(c,0),format_func=lambda x:'Sin evidencia' if x==0 else str(x)) for c in criteria};ev=st.text_area('Evidencias y apoyos',old.get('evidencia',''));ok=st.form_submit_button('Guardar diagnóstico')
  if ok:
   if 0 in scores.values() or not ev.strip(): st.error('Completar criterios y evidencia')
   else: put('diag',key,dict(id=key,asignacion=i,dni=student['dni'],rubrica=scores,evidencia=ev));audit('Diagnóstico guardado',key);st.rerun()
 st.stop()
plans=sorted([x for x in get('plan') if x['asignacion']==i],key=lambda x:x['fecha'],reverse=True)
if menu=='Planificación':
 if n!=total or total==0: st.warning('Completar diagnóstico de todos los alumnos antes de presentar.');st.stop()
 f=st.file_uploader('Planificación anual Word',type=['docx']);reason=st.text_area('Motivo y evidencia del ajuste (si corresponde)')
 if f and st.button('Presentar versión'):
  if plans and not reason.strip(): st.error('Indicar motivo del ajuste')
  else:
   d=Document(io.BytesIO(f.getvalue()));txt='\n'.join(p.text for p in d.paragraphs)+'\n'+'\n'.join(' | '.join(c.text for c in row.cells) for t in d.tables for row in t.rows);v=secrets.token_hex(12);put('plan',v,dict(id=v,asignacion=i,fecha=datetime.now().isoformat(),estado='Presentada',archivo=base64.b64encode(f.getvalue()).decode(),texto=txt,motivo=reason,observaciones=''));audit('Versión presentada',v);st.rerun()
if plans:
 p=st.selectbox('Historial de versiones',plans,format_func=lambda x:x['fecha'][:19]+' · '+x['estado']);st.download_button('Descargar versión',base64.b64decode(p['archivo']),'planificacion.docx');st.text_area('Texto extraído',p['texto'],height=250,disabled=True)
 rules=[('Diagnóstico y propósitos','diagnóstico|propósitos','Plantilla §2'),('Siete pilares','interioridad|comunión|transformación','Marco §3–5; plantilla §3'),('Currículo y evidencias','contenidos|evidencias','Plantilla §4'),('Inclusión y DUA','representación|implicación|ajustes','Plantilla §6; PEI Primaria p.3; Secundaria §13'),('Atención y lectura','atención|lectura','Marco §6; plantilla §7'),('IA y verificación','verificación|autoría','Marco §8.6'),('Evaluación y revisión','rúbrica|retroalimentación','Plantilla §8; Secundaria §10'),('Proyectos y servicio','proyecto|servicio','Plantilla §9')]
 st.subheader('Prechequeo orientativo (no evaluación de calidad)')
 for title,pattern,source in rules:
  found=re.search(pattern,p['texto'],re.I);st.write(title+' — '+('Término localizado; verificar contenido efectivo' if found else 'Revisar ausencia de evidencia explícita')+' · '+source)
 st.info('La detección de palabras no acredita cumplimiento. Dirección debe revisar las respuestas, no los encabezados de la plantilla.')
 st.write('Devolución:',p['observaciones'])
 if admin:
  with st.form('review'):
   state=st.selectbox('Dictamen',['Presentada','Requiere ajustes','Aprobada']);obs=st.text_area('Observaciones y sugerencias fundamentadas',p['observaciones']);ok=st.form_submit_button('Registrar devolución')
   if ok: p.update(estado=state,observaciones=obs);put('plan',p['id'],p);audit('Dictamen '+state,p['id']);st.rerun()
else: st.info('Sin planificación presentada.')
