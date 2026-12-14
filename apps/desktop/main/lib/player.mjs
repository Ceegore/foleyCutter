// Pure player orchestration; adapter is responsible for a single physical player.
// startClip(id, signal) MUST isolate its media load and stop it on abort.
// It returns a promise that settles on ended/error/abort, not on playback start.
export class SequencePlayer {
  #generation = 0;
  #abort = null;
  constructor(startClip, onState = () => {}) {
    this.startClip = startClip;
    this.onState = onState;
  }
  stop() {
    ++this.#generation;
    this.#abort?.abort();
    this.#abort = null;
    this.onState({status:'stopped'});
  }
  async play(ids, mode = 'sequence') {
    if (!Array.isArray(ids) || !ids.length || !['single','sequence','loop'].includes(mode)) throw new Error('BAD_QUEUE');
    const queue = mode === 'single' ? ids.slice(0,1) : ids.slice();
    this.stop();
    const generation = this.#generation;
    const abort = new AbortController();
    this.#abort = abort;
    const current = () => generation === this.#generation && !abort.signal.aborted;
    let played = 0;
    while (current()) {
      let successes = 0;
      for (const id of queue) {
        if (!current()) return {status:'aborted',played};
        this.onState({status:'playing',id});
        if (!current()) return {status:'aborted',played};
        try {
          await this.startClip(id,abort.signal);
          if (!current()) return {status:'aborted',played};
          successes++; played++;
        } catch {
          if (!current()) return {status:'aborted',played};
          this.onState({status:'clip_error',id});
        }
      }
      if (!current()) return {status:'aborted',played};
      if (!successes || mode !== 'loop') {
        const status = successes ? 'ended' : 'all_failed';
        this.#abort = null;
        this.onState({status});
        return {status,played};
      }
      // Yield even if adapter resolves synchronously; stop and UI events can run.
      await new Promise(resolve => setTimeout(resolve,0));
    }
    return {status:'aborted',played};
  }
}
