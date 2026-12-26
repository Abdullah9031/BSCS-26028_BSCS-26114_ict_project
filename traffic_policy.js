(function () {
  'use strict';

  function decide(options) {
    const fixed = options.fixed === true;
    const time = Math.max(0, Number(options.timeInGreen) || 0);
    const activeQ = Math.max(0, Number(options.activeQ) || 0);
    const oppQ = Math.max(0, Number(options.oppQ) || 0);
    const activeWait = Math.max(0, Number(options.activeWait) || 0);
    const oppWait = Math.max(0, Number(options.oppWait) || 0);
    const activeMaxQ = Math.max(0, Number(options.activeMaxQ) || activeQ);
    const oppMaxQ = Math.max(0, Number(options.oppMaxQ) || oppQ);
    const activeEV = options.activeEV === true || Number(options.activeEV) > 0;
    const oppEV = options.oppEV === true || Number(options.oppEV) > 0;
    const arrivalActive = Math.max(0, Number(options.arrivalActive) || 0);
    const arrivalOpp = Math.max(0, Number(options.arrivalOpp) || 0);
    const clearanceTime = Math.max(0, Number(options.clearanceTime) || 3.4);
    const emptyTime = Math.max(0, Number(options.emptyActiveTime) || 0);

    if (fixed) {
      return { switch: time >= 60, reason: 'FIXED CYCLE (60s)' };
    }
    if (activeEV) {
      return { switch: false, reason: 'EV PREEMPTION • HOLD' };
    }
    if (oppEV) {
      return {
        switch: time >= 3.2,
        reason: time >= 3.2 ? 'EV PREEMPTION • SWITCH' : 'EV PREEMPTION • SAFE MIN'
      };
    }
    if (time < 12) {
      return { switch: false, reason: 'MIN GREEN (12s)' };
    }
    if (oppQ > 0 && oppWait >= 30) {
      return { switch: true, reason: 'STARVATION GUARD' };
    }

    const activeArrivalFirst = arrivalActive > 0 &&
      (arrivalOpp === 0 || arrivalActive <= arrivalOpp + clearanceTime);
    const opposingArrivalFirst = arrivalOpp > 0 &&
      (arrivalActive === 0 || arrivalOpp + clearanceTime < arrivalActive);
    if (activeArrivalFirst) {
      return { switch: false, reason: 'PREDICTIVE HOLD • ACTIVE ARRIVAL' };
    }
    if (opposingArrivalFirst) {
      return {
        switch: arrivalOpp <= clearanceTime,
        reason: arrivalOpp <= clearanceTime
          ? 'PREDICTIVE ARRIVAL • CLEARANCE'
          : 'PREDICTIVE HOLD • TIMING GREEN'
      };
    }
    if (oppQ === 0) {
      return { switch: false, reason: 'HOLD • OPP EMPTY' };
    }
    if (emptyTime >= 2) {
      return { switch: true, reason: 'GAP-OUT (EMPTY LANE)' };
    }
    if (time < 24) {
      return { switch: false, reason: 'HYSTERESIS HOLD' };
    }

    const activeScore = activeQ + 0.35 * activeMaxQ + 0.25 * activeWait;
    const oppScore = oppQ + 0.35 * oppMaxQ + 0.25 * oppWait;
    if (oppScore > activeScore * 1.85 + 6) {
      return { switch: true, reason: 'PRESSURE SWITCH' };
    }
    return { switch: false, reason: 'HYSTERESIS HOLD' };
  }

  window.TrafficPolicy = Object.freeze({ decide });
})();
