type SpeechRecognitionResultLike = {
  0: { transcript: string }
  isFinal?: boolean
  length?: number
}

type SpeechRecognitionEventLike = {
  results: ArrayLike<SpeechRecognitionResultLike>
  resultIndex?: number
}

type SpeechRecognitionLike = {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives: number
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
}

type SpeechWindow = Window & {
  SpeechRecognition?: new () => SpeechRecognitionLike
  webkitSpeechRecognition?: new () => SpeechRecognitionLike
}

function recognitionCtor(): (new () => SpeechRecognitionLike) | null {
  const speechWindow = window as SpeechWindow
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition ?? null
}

export function speechRecognitionSupported(): boolean {
  return recognitionCtor() !== null
}

export function voiceAskSupported(): boolean {
  return speechRecognitionSupported() || Boolean(navigator.mediaDevices?.getUserMedia)
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onloadend = () => {
      const result = String(reader.result ?? '')
      const comma = result.indexOf(',')
      resolve(comma >= 0 ? result.slice(comma + 1) : result)
    }
    reader.onerror = () => reject(new Error('Could not read the voice recording.'))
    reader.readAsDataURL(blob)
  })
}

export async function recordQuestion(maxMs = 6000): Promise<{ mimeType: string; audioBase64: string }> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('Microphone recording is not supported in this browser.')
  }
  stopSpeaking()
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
    ? 'audio/webm;codecs=opus'
    : MediaRecorder.isTypeSupported('audio/webm')
      ? 'audio/webm'
      : ''
  const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
  const chunks: BlobPart[] = []
  recorder.ondataavailable = (event) => {
    if (event.data.size) chunks.push(event.data)
  }
  const stopped = new Promise<void>((resolve, reject) => {
    recorder.onstop = () => resolve()
    recorder.onerror = () => reject(new Error('Voice recording failed.'))
  })
  recorder.start()
  await new Promise((resolve) => window.setTimeout(resolve, maxMs))
  if (recorder.state !== 'inactive') recorder.stop()
  await stopped
  stream.getTracks().forEach((track) => track.stop())
  const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
  if (!blob.size) throw new Error('I could not hear a question.')
  return { mimeType: blob.type.split(';')[0] || 'audio/webm', audioBase64: await blobToBase64(blob) }
}

export function stopSpeaking(): void {
  if ('speechSynthesis' in window) window.speechSynthesis.cancel()
}

function collectTranscript(event: SpeechRecognitionEventLike): { finalText: string; interimText: string } {
  let finalText = ''
  let interimText = ''
  for (let index = 0; index < event.results.length; index += 1) {
    const result = event.results[index]
    const piece = result?.[0]?.transcript?.trim() ?? ''
    if (!piece) continue
    if (result.isFinal) finalText = `${finalText} ${piece}`.trim()
    else interimText = `${interimText} ${piece}`.trim()
  }
  return { finalText, interimText }
}

export function listenForQuestion(): Promise<string> {
  const Ctor = recognitionCtor()
  if (!Ctor) {
    return Promise.reject(new Error('Voice input is not supported in this browser.'))
  }
  stopSpeaking()
  return new Promise((resolve, reject) => {
    const recognition = new Ctor()
    let settled = false
    let finalText = ''
    let interimText = ''
    const finish = (callback: () => void) => {
      if (settled) return
      settled = true
      window.clearTimeout(timer)
      try {
        recognition.stop()
      } catch {
        // Recognition may already have stopped.
      }
      callback()
    }
    const heard = () => (finalText || interimText).trim()
    const timer = window.setTimeout(() => {
      const transcript = heard()
      if (transcript) finish(() => resolve(transcript))
      else finish(() => reject(new Error('I could not hear a question.')))
    }, 8000)

    recognition.lang = 'en-IN'
    recognition.continuous = true
    recognition.interimResults = true
    recognition.maxAlternatives = 1
    recognition.onresult = (event) => {
      const next = collectTranscript(event)
      if (next.finalText) finalText = next.finalText
      if (next.interimText) interimText = next.interimText
      if (finalText) finish(() => resolve(finalText))
    }
    const startRecognition = () => {
      if (settled) return
      try {
        recognition.start()
      } catch {
        // Chrome throws if recognition is already running.
      }
    }
    recognition.onerror = (event) => {
      if (event.error === 'no-speech' || event.error === 'aborted') {
        const transcript = heard()
        if (transcript) finish(() => resolve(transcript))
        return
      }
      finish(() =>
        reject(
          new Error(
            event.error === 'not-allowed'
              ? 'Microphone permission was not granted.'
              : event.error === 'network'
                ? 'Voice input failed because speech recognition could not reach the network.'
                : 'Voice input failed.',
          ),
        ),
      )
    }
    recognition.onend = () => {
      if (settled) return
      const transcript = heard()
      if (transcript) finish(() => resolve(transcript))
      else window.setTimeout(startRecognition, 80)
    }
    startRecognition()
  })
}

export function speakAnswer(text: string): void {
  if (!('speechSynthesis' in window) || !text) return
  const speak = () => {
    window.speechSynthesis.cancel()
    if (window.speechSynthesis.paused) window.speechSynthesis.resume()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'en-IN'
    utterance.rate = 1
    window.speechSynthesis.speak(utterance)
  }
  if (window.speechSynthesis.getVoices().length === 0) {
    window.speechSynthesis.onvoiceschanged = () => {
      window.speechSynthesis.onvoiceschanged = null
      speak()
    }
  }
  window.setTimeout(speak, 80)
}
