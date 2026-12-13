/** One asynchronous request in flight, one latest pending value. */
export class GestureQueue<T,R>{
 private pending:{value:T;generation:number}|null=null;
 private running=false;
 private generation=0;
 private closed=false;
 private readonly send:(value:T)=>Promise<R>;
 private readonly paint:(result:R,value:T)=>void;
 private readonly failed:(error:unknown)=>void;
 private readonly idle:()=>void;
 constructor(send:(value:T)=>Promise<R>,paint:(result:R,value:T)=>void,failed:(error:unknown)=>void,idle:()=>void){
  this.send=send;this.paint=paint;this.failed=failed;this.idle=idle;
 }
 push(value:T){if(this.closed)return;this.pending={value,generation:this.generation};void this.pump();}
 cancel(){this.generation++;this.pending=null;}
 close(){this.closed=true;this.cancel();}
 get busy(){return this.running||this.pending!==null;}
 private async pump(){
  if(this.running||this.closed)return;
  this.running=true;
  try{
   while(this.pending&&!this.closed){
    const job=this.pending;this.pending=null;
    try{const result=await this.send(job.value);if(!this.closed&&job.generation===this.generation)this.paint(result,job.value);}
    catch(e){if(!this.closed&&job.generation===this.generation){this.pending=null;this.failed(e);}}
   }
  }finally{this.running=false;if(!this.closed)this.idle();}
 }
}
