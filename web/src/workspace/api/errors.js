export class ApiError extends Error {
  constructor(message, { status, body } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.body = body
  }
}

export class AuthError extends ApiError {
  constructor(message = 'Unauthorized', opts) {
    super(message, opts)
    this.name = 'AuthError'
  }
}

export class ForbiddenError extends ApiError {
  constructor(message = 'Forbidden', opts) {
    super(message, opts)
    this.name = 'ForbiddenError'
  }
}

export class NotFoundError extends ApiError {
  constructor(message = 'Not found', opts) {
    super(message, opts)
    this.name = 'NotFoundError'
  }
}

export class ValidationError extends ApiError {
  constructor(message = 'Validation failed', { detail, ...opts } = {}) {
    super(message, opts)
    this.name = 'ValidationError'
    this.detail = detail
  }
}

export class RateLimitError extends ApiError {
  constructor(message = 'Rate limited', { retryAfter, ...opts } = {}) {
    super(message, opts)
    this.name = 'RateLimitError'
    this.retryAfter = retryAfter
  }
}

export class LockedError extends ApiError {
  constructor(message = 'Locked', opts) {
    super(message, opts)
    this.name = 'LockedError'
  }
}

export class ConflictError extends ApiError {
  constructor(message = 'Conflict', opts) {
    super(message, opts)
    this.name = 'ConflictError'
  }
}

export class NetworkError extends ApiError {
  constructor(message = 'Network error', opts) {
    super(message, opts)
    this.name = 'NetworkError'
  }
}