// Testovi odluke o preusmeravanju na prijavu pri 401 (src/services/authRedirect.js).
// Pokretanje iz foldera frontend/:  npm test
import test from 'node:test'
import assert from 'node:assert/strict'

import { isLoginRequest, shouldRedirectToLogin } from '../src/services/authRedirect.js'

const error = (status, url) => ({ response: { status }, config: { url } })

test('pogresna prijava (401 na /auth/login) ne preusmerava, poruka ostaje na stranici', () => {
  assert.equal(shouldRedirectToLogin(error(401, '/auth/login')), false)
})

test('istekla sesija (401 na ostalim zahtevima) i dalje preusmerava na prijavu', () => {
  for (const url of ['/exams', '/profile', '/auth/me', '/my-results/5', '/exams/3/submit', '/auth/register']) {
    assert.equal(shouldRedirectToLogin(error(401, url)), true, url)
  }
})

test('ostali statusi ne preusmeravaju (npr. 403 Nalog nije aktivan, 400, 500)', () => {
  assert.equal(shouldRedirectToLogin(error(403, '/auth/login')), false)
  assert.equal(shouldRedirectToLogin(error(403, '/exams')), false)
  assert.equal(shouldRedirectToLogin(error(400, '/auth/login')), false)
  assert.equal(shouldRedirectToLogin(error(500, '/exams')), false)
})

test('greska bez odgovora (mreza) ne preusmerava', () => {
  assert.equal(shouldRedirectToLogin({ config: { url: '/exams' } }), false)
  assert.equal(shouldRedirectToLogin(undefined), false)
})

test('prepoznavanje zahteva za prijavu', () => {
  assert.equal(isLoginRequest({ url: '/auth/login' }), true)
  assert.equal(isLoginRequest({ url: '/auth/login/' }), true)
  assert.equal(isLoginRequest({ url: '/auth/login?x=1' }), true)
  assert.equal(isLoginRequest({ url: 'http://localhost:5173/api/auth/login' }), true)
  assert.equal(isLoginRequest({ url: '/auth/logins' }), false)
  assert.equal(isLoginRequest({ url: '/auth/login-history' }), false)
  assert.equal(isLoginRequest({ url: '/exams/auth/login' }), false)
  assert.equal(isLoginRequest({}), false)
  assert.equal(isLoginRequest(undefined), false)
})
