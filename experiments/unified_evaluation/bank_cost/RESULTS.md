# Shared-memory bank contention and TCU operand stalls at K=256

In the original dual-core SimX configuration, for single-tile and dual-tile devices, the binary re-measurement was performed on core 0, with a fixed seed of 1. The tile and K steps were numbered starting from 0. For single-tile and dual-tile devices, the original arbitration results were re-performed, resulting in 136,185 and 139,426 full chain cycles, respectively. The timestamps of all useful TCU issues and operands on core 0 were the same as the previous round. All times were measured within the specified tile or step range, including the first and last issues.

## Arbitration Model and Measurement Methods

In Vortex SimX's `mem/local_mem.cpp` mode, DXA refers to Client 0, while TCU tile buffer refers to Client 1. In original arbitration mode, up to one client can be served per round. DXA is given priority. The 32 banks are each 4 bytes in width. There are 128 bytes per line. DMA can access these banks through two channels, each capable of handling 64 bytes of data. For DXA, reverse-engineer the actual bank address from the written bytes to determine the exact bank where the data is stored. For TCU, calculate the union of all possible banks based on the 64-byte address ranges requested by each device. The original rule of “DMA reads occupy an entire line on the LSU” remains unchanged for SimX.

At the LocalMem arbitration entry, each frame records the valid bank masks, approvals, and waits of the two client leaders. The suspended row requests remain valid for each frame, so the "request cycle" can be greater than the number of row requests that are ultimately approved. Multiple banks covered by the same row request are not accumulated into the device cycle. Here, "the same bank" can come from different address rows.

In each slot configuration, two interventions were triggered at the first launch from tile 8, tile 10, and step 7 of tile 10, targeting only core 0. Mode 1 allows simultaneous access when the bank masks do not intersect, while Mode 2 allows simultaneous access even when they intersect. Updates to the same RAM are performed in the order of DXA writing first and TCU reading later, while the logic of read returns and LSU occupancy is preserved. The simulator enforces the rules from the trigger moment, and statistics are collected until the specified window ends. Each window starts with an independent original execution. All 14 runs passed the checks for numerical values, tile placement, valid WGMMA, and the number of DXA transmissions. The requests/authorizations before each intervention, TCU issues, and unready events were consistent with the baseline for the same slot. The intervention results are used to estimate the impact of removing resource competition in the simulator. No hardware area or frequency cost increase due to the added read ports is modeled.

## Tile 10, the 7th K-step

| Configuration | Within-step span | DXA grant cycles | Cycles with a TCU request at queue head | TCU grant cycles | TCU cycles waiting for DXA | No valid issue and operands unavailable |
|---|---:|---:|---:|---:|---:|---:|
| Single slot, original | 66 | 0 | 9 | 9 | 0 | 27 |
| Dual slots, original | 722 | 534 | 548 | 34 | 514 | 616 |
| Dual slots, allowing concurrency only when the banks do not overlap | 722 | 534 | 548 | 34 | 514 | 616 |
| Dual slots, allowing overlapping banks for simultaneous read and write operations | 210 | 162 | 34 | 34 | 0 | 102 |

The 514 rejected cycles in the two-slot configuration all met three conditions simultaneously: the TCU row read was at the head of the queue, the DXA was allowed to write to at least one bank, and when core 0 had no useful WGMMA issues and the operation data was not ready. The first attempt was the 0th cycle, followed by 507 consecutive rejections from cycles 75 to 581, with the remaining 7 rejections occurring earlier in the cycles. 34 TCU authorizations could be verified under both intervention scenarios. In the single-slot configuration, there were no DXA row writes within the same semantic step; the number of cycles remained 66/27 after relaxing the rules.

In this step, all team leaders of the TCU read coverage covers 32 banks. The number of rejection cycles in each bank directly hit by the DXA in the dual-trough original arbitration is between 16 and 20; specifically, banks 24–31 each have 20 rejection cycles. There is a wait for the entire line read, so each bank has 514 suspended request cycles. Multiple banks can be hit by the DXA in the same cycle. The rules only relax when there is no intersection situation, and no concurrency authorization or time gain was observed in all three target windows.

Allowing overlapping reads and writes reduces excess operand-unready time from 589 to 75 cycles. Bank contention accounts for 514/589 = **87.3%** of that excess, or **83.4%** of all 616 unready cycles in the two-slot run. Of the 656 additional cycles in the step, 512 (**78.0%**) disappear. The remaining wait includes TCU refill, response and warp issue timing; this study does not separate those effects.

## Tile Window

After enabling same-bank reads and writes, we examined cycles with no valid issue and unavailable operands. We took the union of ready bits for the warps actually waiting. For one slot, 22 of 27 cycles had only B unavailable, and 5 also had a mismatch in the required B row key. For two slots those counts were 27 and 75 out of 102. The 75-cycle excess therefore splits into +5 and +70. A was ready throughout. A B row-key mismatch and B refill may coincide. Removing the added observer events reproduced the original traces event for event. [Residual counts](closeout/residual.csv). From unified_evaluation, run `bash run.sh bank_close /tmp/project20-bank-close`.

The sum of the cycles of “no useful issues and unready operands” at the beginning and end of each K-step issue is shown in parentheses. This value is consistent with the previous round's parameters.

| Window | Original, one slot | Original, two slots | Same-cycle reads/writes allowed, one slot | Same-cycle reads/writes allowed, two slots | Excess two-slot span: original → relaxed |
|---|---:|---:|---:|---:|---:|
| tile 8 | 14,005 (1,037) | 16,201 (6,229) | 12,450 (1,593) | 12,638 (1,713) | 2,196 → 188 |
| tile 10 | 13,129 (1,179) | 14,782 (7,610) | 10,282 (1,710) | 10,429 (1,629) | 1,653 → 147 |

These two additional spans have reduced cycles by 2,008 and 1,506 respectively (91.4%, 91.1%). In the original dual-tile configuration, tile 8 had 4,659 TCU rows where read operations were rejected by DXA. Among these, 4,651 instances were due to in-progress operations and no issue overlap. For tile 10, these numbers were 7,225 and 6,212 respectively. Relaxing the arbitration for an entire tile will change the warp issue order and the inter-tile gaps. Therefore, the differences in the number of operations and the total time before and after intervention do not have to be equal. The results from different trigger windows cannot be added together to calculate the overall acceleration of the chain.

[Bank-by-bank statistics](results/banks.csv)  ·  [Window Count](results/summary.csv)  ·  [Focused Step-by-Step Cycle Chart](results/focus_banks.png) . The CSV format has modes 0/1/2, which correspond to original, no intersecting concurrency, and allowed intersecting concurrency, respectively.

## Reproduction

It can be run using the unified_evaluation directory, along with the configured WSL/Linux environment. If the two device programs from the previous round have not yet been created, please execute `bash run.sh step_cost /tmp/project20-step-cost` first. In this process, both sets of binary SHA-256 hashes will be reused and verified again.

```bash
bash run.sh bank_cost /tmp/project20-bank-cost
python3 -B bank_cost/analyze.py /tmp/project20-bank-cost
python3 -B bank_cost/plot.py /tmp/project20-bank-cost
```

To audit the archived data, replace the directories of the last two commands with `bank_cost/results`. Each compressed event file contains a full record of core 0: bank_dx is the approved DXA and the TCU mask that is also at the head of the queue, bank_tc is the approved TCU mask, both in hexadecimal; issue/wait records the warp ID of TCU issues and unready events. The mask bit number equals the bank number.

