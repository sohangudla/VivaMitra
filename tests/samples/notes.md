# Digital Electronics: Timing and Verilog Notes
## Setup and hold time
- Setup time is the minimum time data must be stable before the active clock edge.
- Hold time is the minimum time data must stay stable after the active clock edge.
- If setup or hold time is violated, the flip-flop may become metastable or store the wrong value.
- Ignoring clock skew, the clock period must be at least: clock-to-Q delay + maximum logic delay + setup time.
- Example: 1 ns clock-to-Q + 6 ns logic + 1 ns setup = 8 ns, so the maximum frequency is 125 MHz.
- A setup violation can be fixed by reducing logic delay, adding a pipeline stage or slowing the clock.
- A hold violation is usually fixed by adding delay, such as buffers, in the data path.
- Slowing the clock does not fix a hold violation, because hold is checked at the same clock edge.
## Metastability
- In metastability, a flip-flop output takes an unpredictable time to settle to 0 or 1.
- It can happen when a signal comes from outside or from a different clock domain.
- A two flip-flop synchronizer reduces the chance of failure for a single-bit signal, but does not remove it fully.
## Latch and flip-flop
- A latch is level-sensitive: its output can change while the enable is active.
- A flip-flop is edge-triggered: it samples data only at the clock edge.
- In Verilog, a missing else or an incomplete case in combinational logic can create an unwanted latch.
## Moore and Mealy FSM
- In a Moore machine, the output depends only on the present state.
- In a Mealy machine, the output depends on the present state and the inputs.
- A Mealy machine often needs fewer states and can react to an input in the same clock cycle.
## Blocking and non-blocking
- Use blocking assignment (=) for combinational logic.
- Use non-blocking assignment (<=) for sequential logic, so all registers update together at the clock edge.
