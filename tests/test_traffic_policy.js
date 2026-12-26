'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const context = { window: {} };
vm.runInNewContext(
  fs.readFileSync(path.join(__dirname, '..', 'traffic_policy.js'), 'utf8'),
  context
);
const decide = context.window.TrafficPolicy.decide;

function options(overrides = {}) {
  return {
    timeInGreen: 24,
    activeQ: 0,
    oppQ: 2,
    clearanceTime: 4,
    ...overrides
  };
}

test('waits to switch until the opposing arrival is within clearance time', () => {
  const decision = decide(options({
    arrivalOpp: 8,
    emptyActiveTime: 5
  }));

  assert.equal(decision.switch, false);
  assert.equal(decision.reason, 'PREDICTIVE HOLD • TIMING GREEN');
});

test('starts clearance when the opposing vehicle is due to arrive', () => {
  const decision = decide(options({ arrivalOpp: 3.5 }));

  assert.equal(decision.switch, true);
  assert.equal(decision.reason, 'PREDICTIVE ARRIVAL • CLEARANCE');
});

test('keeps green for an active approach instead of gapping out', () => {
  const decision = decide(options({
    arrivalActive: 2,
    emptyActiveTime: 5
  }));

  assert.equal(decision.switch, false);
  assert.equal(decision.reason, 'PREDICTIVE HOLD • ACTIVE ARRIVAL');
});

test('lets a substantially earlier opposing arrival beat a later active arrival', () => {
  const decision = decide(options({
    arrivalActive: 10,
    arrivalOpp: 2
  }));

  assert.equal(decision.switch, true);
});

test('starvation protection can override arrival timing', () => {
  const decision = decide(options({
    arrivalActive: 1,
    oppWait: 30
  }));

  assert.equal(decision.switch, true);
  assert.equal(decision.reason, 'STARVATION GUARD');
});

test('fixed timing remains independent of predicted arrivals', () => {
  assert.equal(decide(options({
    fixed: true,
    timeInGreen: 59,
    arrivalOpp: 1
  })).switch, false);
  assert.equal(decide(options({
    fixed: true,
    timeInGreen: 60,
    arrivalOpp: 8
  })).switch, true);
});
