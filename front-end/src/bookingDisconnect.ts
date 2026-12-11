export function isBookingDemoDisconnect(event: Event) {
  return event instanceof CloseEvent &&
    event.code === 1012 &&
    event.reason === 'Demo disconnect after booking commit'
}
