import assert from "node:assert/strict";
import test from "node:test";
import { projectStudioNavigation, selectedStudioWorktree } from "../src/studio-projection.ts";

test("Orca project tree displays parent and child without claiming resources", () => {
  const projects=projectStudioNavigation(
    [{external_id:"p",display_name:"Work"}],
    [
      {external_id:"root",project_id:"p",path:"E:/repo",display_name:"Main",branch:"refs/heads/main",parent_id:null},
      {external_id:"child",project_id:"p",path:"E:/repo-child",display_name:"Feature",branch:"refs/heads/feature",parent_id:"root"},
    ],
    "E:/repo", [{path:"E:/repo",branch:"refs/heads/main"}],
    [{resource_id:"r",locator:"E:/repo",active_task_id:"task:occupied"}],
  );
  assert.equal(projects.length,1);
  assert.equal(projects[0].source,"orca");
  assert.equal(projects[0].worktrees[1].parentId,"orca:root");
  assert.equal(projects[0].worktrees[0].claimedBy,null);
});
test("Local Git becomes fallback when Orca is unavailable",()=>{
  const projects=projectStudioNavigation([],[],"E:/roagent",[{path:"E:/roagent",branch:"refs/heads/main"}],[]);
  assert.equal(projects[0].label,"roagent");
  assert.equal(projects[0].worktrees[0].source,"git");
});
test("Runtime worktree is a last resort and preserves active claim",()=>{
  const projects=projectStudioNavigation([],[],null,[],[{resource_id:"r",locator:"E:/repo",active_task_id:"t"}]);
  assert.equal(projects[0].worktrees[0].claimedBy,"t");
});
test("slow Orca discovery cannot replace a different verified Git checkout",()=>{
  const onlyGit = projectStudioNavigation([], [], "E:/roagent",[
    {path:"E:/roagent",branch:"refs/heads/feature"},
  ],[]);
  assert.equal(onlyGit[0].source,"git");
  const initial = selectedStudioWorktree(onlyGit.flatMap(p=>p.worktrees), "git:E:/roagent", "E:/roagent");
  assert.equal(initial.path,"E:/roagent");

  const afterOrca = projectStudioNavigation(
    [{external_id:"p",display_name:"Orca"}],
    [{external_id:"other",project_id:"p",path:"C:/orca",display_name:"Orca worktree",branch:null,parent_id:null}],
    "E:/roagent",[{path:"E:\\roagent",branch:"refs/heads/feature"}],
    [{resource_id:"old",locator:"C:/orca",active_task_id:null}],
  );
  assert.equal(afterOrca.length,2,"Orca must not hide a separate verified Git checkout");
  const selected = selectedStudioWorktree(afterOrca.flatMap(p=>p.worktrees),
    "git:E:/roagent","E:/roagent");
  assert.equal(selected.path,"E:\\roagent");
  assert.equal(selected.source,"git");
  assert.equal(afterOrca[0].source,"orca");
});

test("changing authoritative source of the SAME path retains selected destination",()=>{
  const prior = projectStudioNavigation([], [], "E:/repo",[
    {path:"E:/repo",branch:"refs/heads/main"},
  ],[]);
  assert.equal(prior[0].worktrees[0].source,"git");
  const next = projectStudioNavigation(
    [{external_id:"project1",display_name:"Project"}],
    [{external_id:"root1",project_id:"project1",path:"e:\\repo",display_name:"Main",branch:null,parent_id:null}],
    "E:/repo",[{path:"E:/repo",branch:"refs/heads/main"}],[],
  );
  assert.equal(next.length,1,"Duplicate physical path should be shown only once");
  const selected=selectedStudioWorktree(next.flatMap(p=>p.worktrees),
    prior[0].worktrees[0].id, "E:/repo");
  assert.equal(selected.path,"e:\\repo");
  assert.equal(selected.source,"orca");
  assert.equal(selectedStudioWorktree([], "git:E:/repo", "E:/repo"),null);
  const missingExplicit = selectedStudioWorktree(next.flatMap(p=>p.worktrees),
    "git:missing", "D:/missing");
  assert.equal(missingExplicit,null,"A missing explicit path cannot silently switch worktrees");
});

test("No projects is a valid observed empty state",()=>{
  assert.deepEqual(projectStudioNavigation([],[],null,[],[]),[]);
});