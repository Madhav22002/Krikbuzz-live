import { getPushPublicKey, subscribePush, unsubscribePush } from './api'

const ALERTS_KEY = 'krikbuzz.wicketAlerts'

function urlBase64ToUint8Array(base64: string): BufferSource {
  const padding = '='.repeat((4 - (base64.length % 4)) % 4)
  const normalized = (base64 + padding).replace(/-/g, '+').replace(/_/g, '/')
  const raw = window.atob(normalized)
  const output = new Uint8Array(raw.length)
  for (let index = 0; index < raw.length; index += 1) {
    output[index] = raw.charCodeAt(index)
  }
  return output.buffer
}

export function pushSupported(): boolean {
  return 'Notification' in window
}

export function wicketAlertsEnabled(): boolean {
  return localStorage.getItem(ALERTS_KEY) === 'on' && Notification.permission === 'granted'
}

export async function enableWicketAlerts(token: string): Promise<string> {
  if (!pushSupported()) {
    throw new Error('This browser cannot show notifications.')
  }
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new Error('Notification permission was not granted.')
  }

  localStorage.setItem(ALERTS_KEY, 'on')

  if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
    return 'Wicket alerts are on for this device.'
  }

  try {
    const registration = await navigator.serviceWorker.ready
    const publicKey = await getPushPublicKey(token)
    const subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(publicKey),
    })
    const json = subscription.toJSON()
    if (!json.endpoint || !json.keys?.p256dh || !json.keys.auth) {
      throw new Error('Could not create a push subscription.')
    }
    await subscribePush(token, {
      endpoint: json.endpoint,
      keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
    })
    return 'Wicket alerts are on.'
  } catch {
    return 'Wicket alerts are on. This browser has no push service, so wickets notify while Krikbuzz is open.'
  }
}

export async function disableWicketAlerts(token: string): Promise<void> {
  localStorage.removeItem(ALERTS_KEY)
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) return
  const registration = await navigator.serviceWorker.ready
  const subscription = await registration.pushManager.getSubscription()
  if (!subscription) return
  await unsubscribePush(token, subscription.endpoint)
  await subscription.unsubscribe()
}

export async function showWicketNotification(title: string, body: string): Promise<void> {
  if (!wicketAlertsEnabled()) return
  if ('serviceWorker' in navigator) {
    const registration = await navigator.serviceWorker.ready
    await registration.showNotification(title, {
      body,
      icon: '/icons/icon-192.png',
      tag: 'wicket-live',
    })
    return
  }
  new Notification(title, { body, icon: '/icons/icon-192.png', tag: 'wicket-live' })
}
