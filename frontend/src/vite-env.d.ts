/// <reference types="vite/client" />
/// <reference types="vite-plugin-pwa/client" />
/// <reference types="vite-plugin-pwa/info" />

interface ImportMetaEnv {
  readonly DEV: boolean
  readonly VITE_API_BASE?: string
}

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
}

interface Window {
  SpeechRecognition?: unknown
  webkitSpeechRecognition?: unknown
}
