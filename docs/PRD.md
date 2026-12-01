# Voice AI Platform | Product requirements

**First release · Agreed scope · Pre-implementation**

A developer configures a restaurant receptionist, calls it from a browser, and inspects how a spoken request became a reservation. A successful demo ends with a caller who knows the outcome and a developer who can trace that outcome to the mock reservation service. See the [technical requirements](TRD.md) for the proposed design.

## 1. Purpose and users

The longer-term product is a general-purpose, low-latency voice agent platform with replaceable speech and inference providers. The first release demonstrates one complete workflow for one restaurant.

| Audience | What the demo should let them do |
| --- | --- |
| Developer | Edit receptionist rules in a configuration file, run a call, and diagnose a wrong or delayed response. |
| Caller | Request a table in natural speech, correct details, and hear whether the reservation succeeded. |
| Founder or recruiter evaluating the portfolio | Try a call and inspect the transcript, decisions, tool outcomes, and measured timing behind it. |

## 2. First-release scope

The developer can configure the greeting, opening hours, and maximum party size. Restarting to apply a configuration change is acceptable. The browser console shows microphone activity, received-audio playback for testing, a live transcript, the working booking draft, and a timeline for each call.

The first learning milestone uses push-to-talk. The release adds automatic turn detection so callers can pause naturally. Later milestones include interruption during agent speech and a dashboard where a restaurant operator can edit rules independently.

## 3. Release criteria

All five scenarios must pass. Keep the call trace and mock reservation outcome available for inspection during each test.

| Scenario | Acceptance evidence |
| --- | --- |
| Available slot | The caller agrees to a read-back. Exactly one reservation matches the agreed details, and the spoken confirmation follows service success. |
| Unavailable slot | The agent offers an available alternative and awaits acceptance. Exercise both an initially full slot and a slot taken between the availability check and booking. |
| Booking failure | For a known failure the caller hears that booking failed. For an uncertain outcome the agent says it could not confirm. The developer can locate the tool result or error. |
| Rule change | After the developer lowers the maximum party size and applies the configuration, the next call enforces the new limit. |
| Natural pause | In a hands-free call, a brief pause within a request leaves the turn open long enough to capture its completion and interpret the whole request once. |

Record **end of caller speech to first audible agent response** as a baseline, reporting ordinary turns and tool-using turns separately. The release has no numeric latency gate. Record the booking outcome announcement separately when a pending acknowledgment is spoken first.

## 4. Booking boundaries

A new reservation requires **date, time, party size, and reservation name**. The agent asks for missing or ambiguous details, explains rule violations, and checks availability again when the date, time, or party size changes. A caller seeking to amend or cancel an existing reservation hears that the demo supports new bookings.

Before submission, the agent reads the current details aloud. A correction replaces the relevant draft field and requires another read-back. The caller's agreement authorizes that specific version. Only the reservation service can establish that the booking succeeded.

If recording breaks mid-turn, the caller can reconnect in the same open tab and repeat the interrupted turn. If the booking already succeeded before the disconnect, the caller receives the original outcome. These recovery paths protect the same booking workflow across temporary connection loss.
