import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
export function localDB(){
 const db=new DatabaseSync(':memory:');
 db.exec(readFileSync(new URL('../drizzle/0000_pairing.sql',import.meta.url),'utf8'));
 return {db,prepare(sql){
  const st=db.prepare(sql);
  return {bind(...args){return {async run(){return {meta:st.run(...args)}},async first(){return st.get(...args)??null}}}}
 }}
}
