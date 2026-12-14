"""Research-only Cox-Ross-Rubinstein value with continuous carry."""
from math import exp, isfinite, sqrt


def american_price(kind, spot, strike, years, iv, rate=0., dividend=0., *, steps=128):
    if (kind not in ("put", "call") or type(steps) is not int or not 2 <= steps <= 1024
            or not all(isfinite(x) for x in (spot,strike,years,iv,rate,dividend))
            or min(spot,strike,years,iv) <= 0):
        raise ValueError("Invalid lattice inputs")
    dt = years/steps
    jump = iv*sqrt(dt)
    up, down = exp(jump), exp(-jump)
    carry = exp((rate-dividend)*dt)
    if not down < carry < up:
        raise ValueError("Unstable lattice")
    p = (carry-down)/(up-down)
    discount = exp(-rate*dt)
    sign = 1 if kind=="call" else -1
    payoff = [sign*(spot*exp(jump*j)-strike) for j in range(-steps,steps+1)]
    values = [max(x,0.) for x in payoff[::2]]
    for n in reversed(range(steps)):
        for j in range(n+1):
            hold = discount*((1-p)*values[j]+p*values[j+1])
            values[j] = max(hold,payoff[steps-n+2*j])
    if not isfinite(values[0]):
        raise ValueError("Nonfinite value")
    return values[0]
