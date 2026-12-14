// AudioWorklet runs at the context's requested 16 kHz. Batch 80 ms at a time.
class ClinicRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(1280);
    this.used = 0;
  }
  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    for (const value of input) {
      this.block[this.used++] = Math.round(Math.max(-1, Math.min(1, value)) * 32767);
      if (this.used === this.block.length) {
        this.port.postMessage(this.block);
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor("clinic-recorder", ClinicRecorder);
