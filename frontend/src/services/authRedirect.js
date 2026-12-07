// Kada odgovor 401 treba da izbaci korisnika na stranicu za prijavu.
// Cista logika bez axios-a i DOM-a, da bi mogla da se testira
// (frontend/tests/authRedirect.test.mjs).
//
// 401 na bilo kom zahtevu znaci da je sesija istekla ili token nije ispravan:
// brise se token i ide se na /login (ponasanje od pocetka aplikacije).
// Izuzetak je sam zahtev za prijavu (POST /auth/login): tu 401 znaci pogresan
// email ili lozinku, pa LoginView prikazuje poruku sa servera umesto da se
// stranica ponovo ucita (ranije se poruka zbog toga nikad nije videla).

const LOGIN_PATH = '/auth/login'

// config.url je putanja relativno na baseURL '/api' (npr. '/auth/login'),
// ali moze biti i puna adresa; upit (?...) i zavrsna kosa crta se ne racunaju.
export function isLoginRequest(config) {
  const url = String(config?.url || '').split('?')[0].replace(/\/+$/, '')
  return url === LOGIN_PATH || url.endsWith(`/api${LOGIN_PATH}`)
}

export function shouldRedirectToLogin(error) {
  return error?.response?.status === 401 && !isLoginRequest(error?.config)
}
