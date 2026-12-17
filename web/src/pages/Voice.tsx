import { useEffect, useRef, useState } from "react";
import { ApiError, enc, get, voiceRequest } from "../api";
import type { TrainingEvent } from "../types";

type Phase = "idle" | "opening" | "recording" | "decoding" | "checking" | "loading" | "playing";
type Options = { question: string; edit: (text: string) => void; send: () => void; busy: boolean };

const dictationTerms = [
  ["出汗麻", "出汗吗"], ["痛的是后", "痛的时候"], ["转一道右下", "转移到右下"], ["右下附麻", "右下腹吗"],
  ["急点开始", "几点开始"], ["河手有没有台", "咳嗽有没有痰"], ["何俗有没有台", "咳嗽有没有痰"], ["咳嗽有没有谈", "咳嗽有没有痰"],
  ["又没有慢性", "有没有慢性"], ["支气管盐", "支气管炎"],
  ["即点开始", "几点开始"], ["次数登家", "次数增加"], ["又没有服用", "有没有服用"], ["阿斯匹林", "阿司匹林"],
  ["心房暂动", "心房颤动"], ["滑法灵", "华法林"], ["华法灵", "华法林"], ["教物过敏", "药物过敏"],
  ["狡辩次数", "小便次数"], ["亮过靴压麻", "量过血压吗"], ["出现过心机", "出现过心悸"],
  ["喘不上气势从", "喘不上气是从"], ["磕出来的是", "咳出来的是"], ["黄檀还是白檀", "黄痰还是白痰"],
  ["又没有吃过", "有没有吃过"], ["教辨次数", "小便次数"], ["咳嗽又没有谈", "咳嗽有没有痰"],
  ["右下附", "右下腹"], ["已倒数停", "胰岛素停"],
  ["胸闷气端", "胸闷气短"], ["心季", "心悸"], ["有效物过敏", "有药物过敏"], ["要变次数", "小便次数"], ["停精", "停经"], ["尿泡末", "尿泡沫"],
  ["心电途", "心电图"], ["休克了嘛", "休克了吗"], ["喘不伤气", "喘不上气"], ["咳黄谈", "咳黄痰"],
  ["支气管哮船", "支气管哮喘"], ["阿莫西淋", "阿莫西林"], ["头抱", "头孢"], ["硝酸干油", "硝酸甘油"],
  ["氯比格雷", "氯吡格雷"], ["头包过敏", "头孢过敏"], ["沙丁暗醇", "沙丁胺醇"],
  ["青梅树", "青霉素"], ["二甲双刮", "二甲双胍"], ["吃不落分", "吃布洛芬"], ["替温", "体温"],
] as const;

// A missing digit can still leave a unit in the transcript. Keep those turns manual too.
const verifyDictation = /[0-9０-９]|[零〇一二三四五六七八九十百千万两半]+(?:点|分|天|年|克|片|次|度|瓶|支|粒|包|滴|小时|毫升|单位)|毫克|微克|毫升|毫摩尔|毫米汞柱|国际单位|毫安|剂量|几针|几片|几粒|几支|几个单位|单位|漏打|停打|停针|断药|停药|隔日|每日|每天|每晚|睡前|饭前|饭后|每隔|早中晚|(?:^|[^a-z])(?:bid|tid|qid|qd|qod|prn)(?![a-z])|各一次|早晚|吸入剂|喷雾|滴注|停服|停用|漏服|从来没|并非|没有|阿莫西林|利伐沙班|氯吡格雷|阿托伐他汀|沙丁胺醇|肝素|抗凝|抗生素|％|%|℃|(?:^|[^a-z])(?:mg|mcg|[μµu]g|[μµu]l|ml|mmol|mmhg|iu|bpm|kpa|kg|g|l)(?![a-z])|没|否|不(?!舒服)|无|未|过敏|药|胰岛素|华法林|阿司匹林|青霉素|二甲双胍|头孢|硝酸甘油|布洛芬/i;

export function useVoice(sessionId: string, sealed: boolean, options?: Options) {
  const base = `/api/sessions/${enc(sessionId)}/voice`;
  const [support, setSupport] = useState({ asr: false, tts: false });
  const [probeFailed, setProbeFailed] = useState(false);
  const [probeAttempt, setProbeAttempt] = useState(0);
  const [phase, setPhase] = useState<Phase>("idle");
  const [notice, setNotice] = useState("");
  const [continuous, setContinuous] = useState(false);
  const [read, setRead] = useState(false);
  const [rawDraft, setRawDraft] = useState("");
  const [beforeDictation, setBeforeDictation] = useState("");
  const recorded = useRef<Int16Array | null>(null);
  const current = useRef(options);
  current.current = options;
  const loop = useRef(false);
  const voiceOn = useRef(false);
  const operation = useRef<AbortController | null>(null);
  const finish = useRef<() => void>(() => {});
  const active = useRef(false);

  function begin() {
    operation.current?.abort();
    const next = new AbortController();
    operation.current = next;
    return next.signal;
  }
  function stop(message = "") {
    operation.current?.abort();
    loop.current = false;
    setContinuous(false);
    setPhase("idle");
    setNotice(message);
  }
  function endConversation() {
    if (loop.current) {
      voiceOn.current = false;
      setRead(false);
    }
    stop();
  }
  function toggleRead(on: boolean) {
    voiceOn.current = on;
    setRead(on);
    if (!on) stop();
  }
  useEffect(() => {
    active.current = true;
    recorded.current = null;
    setRawDraft("");
    setBeforeDictation("");
    let disposed = false;
    setSupport({ asr: false, tts: false });
    setRead(false);
    voiceOn.current = false;
    stop();
    setProbeFailed(false);
    get<typeof support>(base).then((v) => { if (!disposed) setSupport(v); })
      .catch(() => { if (!disposed) setProbeFailed(true); });
    const hide = () => { if (document.hidden) endConversation(); };
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", endConversation);
    return () => {
      active.current = false;
      disposed = true;
      operation.current?.abort();
      loop.current = false;
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("pagehide", endConversation);
    };
  }, [base, sealed, probeAttempt]);

  function later(signal: AbortSignal, fn: () => void, ms: number) {
    const id = window.setTimeout(() => { if (!signal.aborted) fn(); }, ms);
    signal.addEventListener("abort", () => clearTimeout(id), { once: true });
    return id;
  }

  async function play(event: TrainingEvent, auto = false) {
    if (!active.current || document.hidden || !event.result.answer || (auto && !voiceOn.current)) return;
    if (!auto) stop();
    const signal = begin();
    setPhase("loading");
    setNotice("正在合成患者语音…");
    const timer = later(signal, () => stop("语音合成超时，可稍后重听"), 45000);
    try {
      const response = await voiceRequest(base + "/answers/" + enc(event.event_id), signal);
      const blob = await response.blob();
      if (signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      signal.addEventListener("abort", () => {
        audio.onended = audio.onerror = null;
        audio.pause();
        URL.revokeObjectURL(url);
      }, { once: true });
      audio.onerror = () => stop("播放失败，可点重听");
      audio.onended = () => {
        if (loop.current && !current.current?.question && !current.current?.busy) void listen(true);
        else stop();
      };
      await audio.play();
      if (signal.aborted) return;
      clearTimeout(timer);
      setPhase("playing");
      setNotice("患者正在回答");
    } catch (err) {
      if (!signal.aborted) stop(err instanceof ApiError ? err.message : "无法自动播放，请点重听");
    }
  }

  // Keep only the last unsent segment in memory. Listening cancels automatic send.
  async function checkRecording() {
    const samples = recorded.current;
    if (!samples) return;
    stop();
    const signal = begin();
    try {
      const context = new AudioContext();
      signal.addEventListener("abort", () => { void context.close(); }, {once: true});
      const buffer = context.createBuffer(1, samples.length, 16000);
      const channel = buffer.getChannelData(0);
      for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      source.onended = () => {
        if (signal.aborted) return;
        stop("已暂停自动发送，请确认后手动发送");
        if (dictationTerms.some(([heard]) => current.current?.question.includes(heard))) setPhase("checking");
      };
      await context.resume();
      if (signal.aborted) return;
      setPhase("playing");
      setNotice("正在回听本段录音");
      source.start();
    } catch {
      if (!signal.aborted) stop("回听不可用，请核对转写或重新录音");
    }
  }

  async function recognize(pcm: Int16Array<ArrayBuffer>, signal: AbortSignal) {
    setPhase("decoding");
    setNotice("正在转写…");
    const timer = later(signal, () => stop("转写超时，可重试或输入文字"), 20000);
    try {
      const response = await voiceRequest(base + "/transcribe", signal, pcm);
      const { text } = await response.json();
      if (signal.aborted || !current.current) return;
      clearTimeout(timer);
      if (!text?.trim()) return stop("没听清，请重说");
      const before = current.current.question;
      const separator = before && !/[，。？！、,;；?!.\s]$/.test(before) && !/^[，。？！、,;；?!.]/.test(text.trim()) ? "，" : "";
      const draft = before + separator + text.trim();
      recorded.current = pcm;
      setBeforeDictation(before);
      setRawDraft(draft);
      current.current.edit(draft);
      // Do not suggest a dose, a change of medication status or a polarity reversal.
      if (/时好客|廷用|还在不用|可血队|咳瘀|部落分|吃玩位|没有再土|有没有可选|[左右]边先码/.test(draft)) {
        loop.current = false;
        setContinuous(false);
        return stop("部分转写无法确认，请核对数量、用药和原意后手动发送");
      }
      if (dictationTerms.some(([heard]) => draft.includes(heard))) {
        loop.current = false;
        setContinuous(false);
        setPhase("checking");
        setNotice("疑似转写错误，已暂停发送");
        return;
      }
      if (verifyDictation.test(draft)) {
        loop.current = false;
        setContinuous(false);
        return stop("含数字、否定或用药信息，请确认原意后手动发送");
      }
      if (!loop.current) return stop("转写已填入问诊框，请校对后发送");
      setPhase("checking");
      setNotice("3 秒后自动发送，编辑文字可暂停");
      later(signal, () => {
        const latest = current.current;
        if (!latest || latest.busy || latest.question !== draft || document.hidden) return stop("已暂停，请校对后发送");
        setPhase("idle");
        setNotice("等待患者回答");
        latest.send();
      }, 3000);
    } catch (err) {
      if (!signal.aborted) stop(err instanceof ApiError ? err.message : "转写失败，请重试或输入文字");
    }
  }

  async function listen(repeat: boolean) {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) return stop("请使用支持麦克风的浏览器，通过 HTTPS 或本机地址访问");
    const signal = begin();
    loop.current = repeat;
    setContinuous(repeat);
    if (support.tts) toggleRead(true);
    setPhase("opening");
    setNotice("请允许使用麦克风");
    try {
      const context = new AudioContext({ sampleRate: 16000 });
      let mic: MediaStream | undefined;
      let node: AudioWorkletNode | undefined;
      const release = () => {
        mic?.getTracks().forEach(track => track.stop());
        node?.port.close();
        node?.disconnect();
        if (context.state !== "closed") void context.close();
      };
      signal.addEventListener("abort", release, { once: true });
      await context.resume();
      await context.audioWorklet.addModule("/assets/voice-worklet.js");
      if (signal.aborted) return;
      mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      if (signal.aborted) return release();
      node = new AudioWorkletNode(context, "clinic-recorder");
      context.createMediaStreamSource(mic).connect(node).connect(context.destination);
      const pcm = new Int16Array(16000 * 30);
      let size = 0, voiced = 0, quiet = 0, done = false;
      setPhase("recording");
      setNotice(repeat ? "正在听，停顿后转写，3 秒后自动发送" : "正在听，结束后可校对文字");
      const deadline = later(signal, () => finish.current(), 30000);
      finish.current = () => {
        if (done || signal.aborted) return;
        done = true;
        clearTimeout(deadline);
        release();
        if (voiced < 2) return stop("没听清，请靠近麦克风重说");
        if (repeat && quiet < 12) {
          loop.current = false;
          setContinuous(false);
        }
        void recognize(pcm.slice(0, size), signal);
      };
      mic.getAudioTracks()[0].onended = () => { if (!signal.aborted && !done) stop("麦克风已断开"); };
      node.port.onmessage = ({ data }: MessageEvent<Int16Array>) => {
        if (signal.aborted || done) return;
        const chunk = data.subarray(0, pcm.length - size);
        pcm.set(chunk, size);
        size += chunk.length;
        const power = chunk.reduce((sum, v) => sum + v * v, 0) / chunk.length;
        if (power > 300 ** 2) { voiced++; quiet = 0; } else quiet++;
        if (size === pcm.length || (voiced >= 2 && quiet >= 12)) finish.current();
        else if (voiced < 2 && size >= 16000 * 8) stop("未检测到说话，已关闭麦克风");
      };
    } catch (err) {
      if (!signal.aborted) stop(err instanceof DOMException && err.name === "NotAllowedError"
        ? "麦克风权限未开启，可在浏览器网站设置中允许或改用文字"
        : "无法启动录音，请检查麦克风或改用文字");
    }
  }

  const capturing = ["opening", "recording", "decoding"].includes(phase);
  const suggestion = phase === "checking" && options && !sealed
    ? dictationTerms.find(([heard]) => options.question.includes(heard)) : undefined;
  const controls = probeFailed ? <div className="voice-row">
    <span role="status">语音服务连接失败</span>
    <button type="button" className="btn btn-sm" disabled={options?.busy}
      onClick={() => setProbeAttempt(n => n + 1)}>重新连接语音</button>
  </div> : (support.asr || support.tts) && (!sealed || phase !== "idle" || notice) && <div className="voice-row">
    {!sealed && support.asr && (phase === "recording"
      ? <button className="btn btn-sm" type="button" onClick={() => finish.current()}>结束录音</button>
      : <button className="btn btn-sm" type="button" disabled={options?.busy || capturing} onClick={() => listen(false)}>语音输入</button>)}
    {!sealed && support.asr && support.tts && !continuous && <button type="button" className="btn btn-sm"
      title="说完后留 3 秒校对，自动发送并在患者回答后继续听"
      disabled={!!options?.question || options?.busy || capturing} onClick={() => listen(true)}>连续对话</button>}
    {support.tts && !sealed && !continuous && !capturing && <label className="small"><input type="checkbox" checked={read}
      onChange={e => toggleRead(e.target.checked)} /> 朗读回答</label>}
    {(phase !== "idle" || continuous) && <button className="btn btn-sm" type="button" onClick={endConversation}>
      {continuous ? "结束对话" : capturing ? "取消录音" : phase === "checking" ? "结束校对" : "停止播放"}</button>}
    <span role="status" className="small muted">{notice}</span>
    {!sealed && options && rawDraft && options.question && !capturing && <>
      {recorded.current && phase !== "playing" && <button type="button" className="btn btn-link btn-sm" disabled={options.busy}
        onClick={() => void checkRecording()}>回听本段录音</button>}
      {rawDraft !== options.question && <button type="button" className="btn btn-link btn-sm" disabled={options.busy}
        onClick={() => { stop("已恢复转写原文，请校对后发送"); options.edit(rawDraft); }}>恢复转写原文</button>}
      {options.question === rawDraft && <button type="button" className="btn btn-link btn-sm" disabled={options.busy}
        onClick={() => { stop("已撤销本段录音"); recorded.current = null; options.edit(beforeDictation); setRawDraft(""); }}>撤销本段转写</button>}
    </>}
    {suggestion && options && <button type="button" className="btn btn-link btn-sm"
      disabled={options.busy} onClick={() => {
        const corrected = options.question.replace(suggestion[0], suggestion[1]);
        options.edit(corrected);
        if (dictationTerms.some(([heard]) => corrected.includes(heard))) {
          setNotice("还有疑似转写错误，请继续校对");
        } else {
          stop("已修改，请校对后发送");
        }
      }}>
      将“{suggestion[0]}”改为“{suggestion[1]}”
    </button>}
  </div>;
  return { controls, capturing, stop, play,
    beforeSend: () => {
      recorded.current = null;
      setRawDraft("");
      setBeforeDictation("");
      if (loop.current) { operation.current?.abort(); setPhase("idle"); setNotice("等待患者回答"); }
      else stop();
    },
    replay: (event: TrainingEvent) => support.tts && event.action === "ask" && event.result.answer
      ? <button type="button" className="btn btn-link btn-sm" disabled={capturing || options?.busy}
          aria-label={`重听第 ${event.seq} 条患者回答`} onClick={() => play(event)}>重听</button> : null,
  };
}
