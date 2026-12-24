import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import FederationCenter from "../../src/components/FederationCenter";
import { requestJson } from "../../src/api";
vi.mock("../../src/api", () => ({requestJson:vi.fn()}));

const pending = {node_id:"site-a", site_name:"Hospital A", connection_state:"PENDING_APPROVAL",
  approved:false, suspended:false, credential_status:"ACTIVE", health_reachable:null};
const active = {...pending, approved:true, connection_state:"ONLINE", health_reachable:true};
const monitor = {worker_running:true, poll_interval_s:10};
const button = name => screen.getByRole("button",{name});
const click = async name => act(async()=>{fireEvent.click(button(name));});
const tick = async (ms=1) => act(async()=>{await vi.advanceTimersByTimeAsync(ms);});
let nodes, worker, offline, events, deny, delayed;
beforeEach(()=>{
  vi.useFakeTimers();
  requestJson.mockReset();
  nodes=[]; worker={...monitor,last_cycle_at:new Date().toISOString()};
  offline=false; events=[]; deny=false; delayed=null;
  requestJson.mockImplementation(async (path,opts)=>{
    if(offline) throw Error("Connection lost");
    if(path.endsWith("/status")){
      if(delayed) return delayed;
      return {nodes,counts:{},health_monitor:worker};
    }
    if(path.includes("/events")) return {items:events};
    if(path.endsWith("/invitations")) return {invitation_id:"example",node_id:"site-a",
      expires_at:new Date(Date.now()+600000).toISOString(),enrollment_token:"synthetic-credential"};
    if(path.endsWith("/site-a/approve") && opts.method==="POST"){
      if(deny) throw Error("Approval refused");
      delayed=null;
      nodes=[{...active,connection_state:"VERIFYING",health_reachable:null}];
      return nodes[0];
    }
    throw Error("Unexpected request");
  });
});
afterEach(()=>{cleanup();vi.useRealTimers();});
async function mount(role="admin"){
  const view=render(<FederationCenter user={{role}}/>);
  await tick();
  return view;
}
async function invite(){
  await mount();
  await click(/Add Hospital/);
  fireEvent.change(screen.getByLabelText(/Hospital Node ID/i),{target:{value:"site-a"}});
  await click(/Create Invitation/);
}
async function register(item=pending){
  await invite();
  nodes=[item];
  await tick(5000);
}
it("opens the enrollment form and masks the invitation", async()=>{
  await invite();
  expect(screen.queryByText("synthetic-credential")).toBeNull();
  await click("Reveal");
  expect(screen.getByText("synthetic-credential")).toBeTruthy();
});
it.each(["viewer","reviewer","researcher"])("hides administration from %s",async role=>{
  nodes=[pending];await mount(role);
  expect(screen.queryByRole("button",{name:/Approve|Add Hospital|Suspend|Rotate|Revoke/})).toBeNull();
});
it("passes polled registrations into the wizard and approves through the parent", async()=>{
  await register();
  await click("Approve Hospital");
  expect(requestJson).toHaveBeenCalledWith("/api/federation/nodes/site-a/approve",expect.objectContaining({method:"POST"}));
  expect(screen.getByText(/Verifying authenticated/)).toBeTruthy();
  expect(screen.queryByText(/connected and verified/)).toBeNull();
  nodes=[active];await tick(5000);
  expect(screen.getByText(/connected and verified/)).toBeTruthy();
});
it.each(["CREDENTIAL_REVOKED","CREDENTIAL_INVALID","CREDENTIAL_MISSING","SUSPENDED","CREDENTIAL_RECOVERY_REQUIRED"])("blocks %s approval",async state=>{
  await register({...pending,credential_status:state});
  expect(screen.queryByRole("button",{name:/^Approve/})).toBeNull();
});
it("surfaces approval failure inside the wizard and allows retry",async()=>{
  await register();deny=true;await click("Approve Hospital");
  expect(screen.getByRole("alert").textContent).toContain("Approval refused");
  deny=false;await click("Approve Hospital");
  expect(screen.getByText(/Verifying authenticated/)).toBeTruthy();
});
it.each(["Active","Stopped","Unavailable","Delayed","Awaiting first cycle"])("reports monitor %s",async label=>{
  if(label==="Stopped") worker.worker_running=false;
  if(label==="Unavailable") worker=null;
  if(label==="Delayed") worker.last_cycle_at=new Date(Date.now()-60000).toISOString();
  if(label==="Awaiting first cycle") worker.last_cycle_at=null;
  await mount();expect(screen.getByText("Monitor: "+label)).toBeTruthy();
});
it("distinguishes failed callbacks from an overdue worker",async()=>{
  worker.last_successful_cycle_at=new Date(Date.now()-120000).toISOString();
  await mount();expect(screen.getByText("Monitor: Active")).toBeTruthy();
});
it("marks stale information and recovers on polling",async()=>{
  await mount();offline=true;await tick(5000);
  expect(screen.getByText(/showing last known/)).toBeTruthy();
  expect(screen.queryByText("Monitor: Active")).toBeNull();
  offline=false;await tick(5000);expect(screen.getByText("Monitor: Active")).toBeTruthy();
});
it("discards obsolete polling results after approval",async()=>{
  await register();
  let resolve;
  delayed=new Promise(done=>{resolve=done;});
  await tick(5000);await click("Approve Hospital");
  await act(async()=>resolve({nodes:[pending],counts:{}}));
  expect(screen.getByText(/Verifying authenticated/)).toBeTruthy();
});
it("aborts unfinished reads and stops polling on unmount",async()=>{
  delayed=new Promise(()=>{});const view=await mount();
  const opts=requestJson.mock.calls[0][1];view.unmount();
  expect(opts.signal.aborted).toBe(true);await tick(10000);
  expect(requestJson).toHaveBeenCalledTimes(2);
});
it.each(["Enter"," ","click"])("opens topology details with %s",async key=>{
  nodes=[active];await mount();const item=button(/Hospital A,/);
  if(key==="click") fireEvent.click(item);else fireEvent.keyDown(item,{key});
  expect(screen.getByText(/— Details/)).toBeTruthy();
});
it("filters activity by hospital",async()=>{
  nodes=[active]; events=["a","b"].map(id=>({id,node_id:"site-"+id,event_type:"event-"+id}));
  await mount();expect(screen.getByText("event-b")).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/Filter events/),{target:{value:"site-a"}});
  expect(screen.queryByText("event-b")).toBeNull();expect(screen.getByText("event-a")).toBeTruthy();
});
