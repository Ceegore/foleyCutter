// Renderer reference adapter. resolveUrl MUST return an authorized opaque media URL;
// do not accept paths or untrusted URLs. Only one live element, new element per clip
// prevents late events on an obsolete element from finishing the next clip.
export function createMediaAdapter({resolveUrl,makeAudio=()=>new Audio(),startTimeoutMs=10000}){
  if(typeof resolveUrl!=='function'||typeof makeAudio!=='function'||!Number.isSafeInteger(startTimeoutMs)||startTimeoutMs<1)throw new Error('BAD_ADAPTER_CONFIG');
  let active=null;
  const abortError=()=>Object.assign(new Error('PLAY_ABORTED'),{name:'AbortError'});
  function stop(){active?.finish(abortError());}
  function startClip(id,signal){
    if(signal?.aborted)return Promise.reject(abortError());
    stop();
    return new Promise((resolve,reject)=>{
      let audio=null,settled=false,started=false,timer;
      const slot={finish,audio:null,started:false};active=slot;
      const ended=()=>finish();const error=()=>finish(new Error('MEDIA_ERROR'));
      const abort=()=>finish(abortError());
      function finish(err){
        if(settled)return;settled=true;clearTimeout(timer);signal?.removeEventListener('abort',abort);
        if(active===slot)active=null;
        if(audio){
          audio.removeEventListener('ended',ended);audio.removeEventListener('error',error);
          try{audio.pause();audio.removeAttribute('src');audio.load();}catch{} // cleanup best effort
        }
        if(err)reject(err);else resolve();
      }
      signal?.addEventListener('abort',abort,{once:true});
      timer=setTimeout(()=>finish(new Error('MEDIA_START_TIMEOUT')),startTimeoutMs);
      void (async()=>{
        try{
          const url=await resolveUrl(id);
          if(settled)return;
          if(typeof url!=='string'||!url)throw new Error('MEDIA_URL_INVALID');
          audio=makeAudio();slot.audio=audio;
          audio.addEventListener('ended',ended);audio.addEventListener('error',error);
          audio.preload='auto';audio.loop=false;audio.src=url;
          await audio.play();
          if(settled)return;
          started=true;slot.started=started;clearTimeout(timer);
        }catch(e){if(!settled)finish(e instanceof Error?e:new Error('MEDIA_PLAY_FAILED'));}
      })();
    });
  }
  return {startClip,stop,pause(){if(!active?.started)return false;active.audio.pause();return true;},
    async resume(){const slot=active;if(!slot?.started)return false;try{await slot.audio.play();return active===slot;}catch(e){slot.finish(e);return false;}},
    get playing(){return Boolean(active?.started&&!active.audio.paused);}};
}
