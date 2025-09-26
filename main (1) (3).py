from fastapi import FastAPI, HTTPException, Body
from pydantic import BaseModel
from typing import List, Dict, Union, Optional
from google import genai
from google.genai import types
from json import dumps

# --- SETUP AND INITIALIZATION ---
app = FastAPI(title="Agent-Powered Student Manager")

try:
    # !!! REPLACE THIS WITH YOUR REAL KEY !!!
    client = genai.Client(api_key='YOUR_GEMINI_API_KEY') 
except Exception:
    client = None

# --- DATA VALIDATION ---
class Student(BaseModel):
    name: str
    age: int
    gender: str
    email: str

# --- DATA STORAGE ---
students: List[Dict[str, Union[str, int]]] = []
next_student_id = 1 

# --- ASSIGNMENT 1 ENDPOINTS (Keep working) ---

@app.get("/students", response_model=List[Student], tags=["Week 1 API"])
def get_students():
    return students

@app.get("/students/{student_id}", response_model=Student, tags=["Week 1 API"])
def get_student(student_id: int):
    for student in students:
        if student.get("id") == student_id:
            return student
    raise HTTPException(status_code=404, detail=f"Student with ID {student_id} not found.")

@app.post("/students", response_model=Student, status_code=201, tags=["Week 1 API"])
def add_student_api(student: Student):
    global next_student_id
    
    for s in students:
        if s.get("email") == student.email:
            raise HTTPException(status_code=400, detail=f"Email '{student.email}' is already in use.")

    student_data = student.dict()
    student_data["id"] = next_student_id
    next_student_id += 1
    students.append(student_data)
    
    return student_data

@app.put("/students/{student_id}", response_model=Student, tags=["Week 1 API"])
def update_student_api(student_id: int, updated_details: Student):
    for index, student in enumerate(students):
        if student.get("id") == student_id:
            new_data = updated_details.dict()
            new_data["id"] = student_id
            
            for s in students:
                if s.get("email") == new_data["email"] and s.get("id") != student_id:
                     raise HTTPException(status_code=400, detail=f"Email '{new_data['email']}' is already in use.")
            
            students[index] = new_data
            return new_data
    raise HTTPException(status_code=404, detail=f"Student with ID {student_id} not found.")

@app.delete("/students/{student_id}", status_code=204, tags=["Week 1 API"])
def delete_student_api(student_id: int):
    global students
    original_length = len(students)
    students = [student for student in students if student.get("id") != student_id]
    
    if len(students) == original_length:
        raise HTTPException(status_code=404, detail=f"Student with ID {student_id} not found.")

# --- ASSIGNMENT 2: AGENT TOOL FUNCTIONS ---

def find_student_index(student_id: int) -> Optional[int]:
    try: student_id = int(student_id)
    except ValueError: return None
    for index, student in enumerate(students):
        if student.get("id") == student_id: return index
    return None

def check_email_unique(email: str, exclude_id: Optional[int] = None) -> bool:
    for student in students:
        if student.get("email") == email and student.get("id") != exclude_id: return False
    return True

# Tool 1: add_user
def add_user(name: str, age: int, gender: str, email: str) -> str:
    """Adds a new student. Gender must be 'male', 'female', or 'other'. Email must be unique."""
    global next_student_id
    
    gender_lower = gender.lower()
    if gender_lower not in ["male", "female", "other"]:
        return f"Error: Invalid gender '{gender}'. Must be male, female, or other."

    if not check_email_unique(email):
        return f"Error: Email '{email}' is already in use."

    student_data = {
        "id": next_student_id,
        "name": name,
        "age": age,
        "gender": gender_lower,
        "email": email
    }
    students.append(student_data)
    next_student_id += 1
    
    return f"Added {name} successfully."

# Tool 2: update_user
def update_user(id: int, name: Optional[str] = None, age: Optional[int] = None, gender: Optional[str] = None, email: Optional[str] = None) -> str:
    """Updates a student's details by ID. ID must exist and email must remain unique if changed."""
    index = find_student_index(id)
    if index is None:
        return f"User {id} not found."

    if email and not check_email_unique(email, exclude_id=id):
        return f"Error: Email '{email}' is already in use by another user."

    student = students[index]
    if name is not None: student["name"] = name
    if age is not None: student["age"] = age
    if gender is not None: 
        gender_lower = gender.lower()
        if gender_lower not in ["male", "female", "other"]:
            return f"Error: Invalid gender '{gender}'. Must be male, female, or other."
        student["gender"] = gender_lower
    if email is not None: student["email"] = email

    return f"Updated user {id} successfully."

# Tool 3: delete_user
def delete_user(id: int) -> str:
    """Deletes the student with the given ID. ID must exist."""
    index = find_student_index(id)
    if index is None:
        return f"User {id} not found."
        
    del students[index]
    return f"Deleted user {id} successfully."

# Tool 4: get_user
def get_user(id: int) -> str:
    """Returns the user object (JSON) for the given ID. ID must exist."""
    index = find_student_index(id)
    if index is None:
        return f"User {id} not found."

    return dumps(students[index])

# Tool 5: list_users
def list_users() -> str:
    """Returns the full list of students (JSON array)."""
    return dumps(students)


# --- ASSIGNMENT 2: AGENT ROUTE ---

class AgentCommand(BaseModel):
    prompt: str

@app.post("/agent/command", tags=["Agent"])
async def agent_command(body: AgentCommand = Body(..., embed=True)):
    """Sends a natural language prompt to the Gemini agent and returns the result."""
    if client is None:
        raise HTTPException(status_code=500, detail="Gemini client not initialized. Check API Key.")
        
    prompt = body.prompt
    tools = [add_user, update_user, delete_user, get_user, list_users]

    config = types.GenerateContentConfig(
        system_instruction="You are an agent that manages a student list using provided tools. Only use the tools. After a successful tool call, return only the tool's output string without any extra conversational text. Keep responses short and clean."
    )

    response = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=prompt,
        config=config,
        tools=tools,
    )
    
    if response.function_calls:
        tool_results = []
        for function_call in response.function_calls:
            tool_name = function_call.name
            tool_args = dict(function_call.args)
            
            tool_func = globals().get(tool_name)
            if tool_func:
                result = tool_func(**tool_args)
                tool_results.append(types.Part.from_function_response(
                    name=tool_name, 
                    response={"result": result}
                ))
            
        final_response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[prompt] + tool_results,
            config=config,
            tools=tools
        )
        
        return {"result": final_response.text}
        
    return {"result": response.text}