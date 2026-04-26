from fastapi import FastAPI, Depends, HTTPException, status, Request, Form, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from typing import Optional, List
from datetime import timedelta
from pydantic import ValidationError
import models
import schemas
import auth
from database import engine, SessionLocal, get_db

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="在线问答社区")

templates = Jinja2Templates(directory="templates")

@app.get("/", response_class=HTMLResponse)
async def index(
    request: Request,
    sort: str = "latest",
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(auth.get_current_user)
):
    if sort == "hot":
        questions = db.query(models.Question).order_by(
            desc(models.Question.view_count + func.coalesce(
                db.query(func.sum(models.Answer.like_count))
                .filter(models.Answer.question_id == models.Question.id)
                .as_scalar(), 0
            )),
            desc(models.Question.created_at)
        ).all()
    else:
        questions = db.query(models.Question).order_by(
            desc(models.Question.created_at)
        ).all()
    
    question_responses = []
    for q in questions:
        author = db.query(models.User).filter(models.User.id == q.author_id).first()
        question_responses.append(schemas.QuestionResponse(
            id=q.id,
            title=q.title,
            description=q.description,
            author_id=q.author_id,
            author_email=author.email if author else "已删除",
            created_at=q.created_at,
            view_count=q.view_count,
            answer_count=q.answer_count,
            like_count=q.like_count,
            is_solved=q.is_solved
        ))
    
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "questions": question_responses,
            "current_user": current_user,
            "sort": sort
        }
    )

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request, "error": None})

@app.post("/register")
async def register(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    if len(password) < 8:
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": "密码长度不能少于8位"}
        )
    
    password_bytes = password.encode('utf-8')
    if len(password_bytes) > 72:
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": "密码太长，请使用不超过72字节的密码（约24个中文字符或72个英文字符）"}
        )
    
    try:
        user_create = schemas.UserCreate(email=email, password=password)
    except ValidationError as e:
        error_msg = e.errors()[0].get('msg', '输入验证失败') if e.errors() else '输入验证失败'
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": error_msg}
        )
    
    if auth.get_user_by_email(db, email):
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": "该邮箱已被注册"}
        )
    
    auth.create_user(db, user_create)
    return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})

@app.post("/login")
async def login(
    request: Request,
    response: Response,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    user = auth.authenticate_user(db, email, password)
    if not user:
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": "邮箱或密码错误"}
        )
    
    access_token = auth.create_access_token(
        data={"sub": user.id},
        expires_delta=timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    
    response = RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    response.set_cookie(key="access_token", value=f"Bearer {access_token}", httponly=True)
    return response

@app.get("/logout")
async def logout(response: Response):
    response = RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    response.delete_cookie(key="access_token")
    return response

@app.get("/ask", response_class=HTMLResponse)
async def ask_question_page(
    request: Request,
    current_user: models.User = Depends(auth.get_current_active_user)
):
    return templates.TemplateResponse(
        "ask.html",
        {"request": request, "current_user": current_user, "error": None}
    )

@app.post("/ask")
async def ask_question(
    request: Request,
    title: str = Form(...),
    description: str = Form(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_active_user)
):
    try:
        question_create = schemas.QuestionCreate(title=title, description=description)
    except ValidationError as e:
        error_msg = e.errors()[0].get('msg', '输入验证失败') if e.errors() else '输入验证失败'
        return templates.TemplateResponse(
            "ask.html",
            {"request": request, "current_user": current_user, "error": error_msg}
        )
    
    db_question = models.Question(
        title=question_create.title,
        description=question_create.description,
        author_id=current_user.id
    )
    db.add(db_question)
    db.commit()
    db.refresh(db_question)
    
    return RedirectResponse(url=f"/question/{db_question.id}", status_code=status.HTTP_302_FOUND)

@app.get("/question/{question_id}", response_class=HTMLResponse)
async def question_detail(
    request: Request,
    question_id: int,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(auth.get_current_user)
):
    question = db.query(models.Question).filter(models.Question.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="问题不存在")
    
    question.view_count += 1
    db.commit()
    db.refresh(question)
    
    author = db.query(models.User).filter(models.User.id == question.author_id).first()
    question_response = schemas.QuestionResponse(
        id=question.id,
        title=question.title,
        description=question.description,
        author_id=question.author_id,
        author_email=author.email if author else "已删除",
        created_at=question.created_at,
        view_count=question.view_count,
        answer_count=question.answer_count,
        like_count=question.like_count,
        is_solved=question.is_solved
    )
    
    answers = db.query(models.Answer).filter(
        models.Answer.question_id == question_id
    ).order_by(
        desc(models.Answer.is_accepted),
        desc(models.Answer.created_at)
    ).all()
    
    answer_responses = []
    liked_answers = set()
    for a in answers:
        a_author = db.query(models.User).filter(models.User.id == a.author_id).first()
        answer_responses.append(schemas.AnswerResponse(
            id=a.id,
            content=a.content,
            author_id=a.author_id,
            author_email=a_author.email if a_author else "已删除",
            question_id=a.question_id,
            created_at=a.created_at,
            like_count=a.like_count,
            is_accepted=a.is_accepted
        ))
        
        if current_user:
            existing_like = db.query(models.AnswerLike).filter(
                models.AnswerLike.user_id == current_user.id,
                models.AnswerLike.answer_id == a.id
            ).first()
            if existing_like:
                liked_answers.add(a.id)
    
    is_owner = current_user is not None and current_user.id == question.author_id
    
    return templates.TemplateResponse(
        "question.html",
        {
            "request": request,
            "question": question_response,
            "answers": answer_responses,
            "current_user": current_user,
            "is_owner": is_owner,
            "liked_answers": liked_answers
        }
    )

@app.post("/question/{question_id}/answer")
async def post_answer(
    question_id: int,
    content: str = Form(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_active_user)
):
    question = db.query(models.Question).filter(models.Question.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="问题不存在")
    
    if question.is_solved:
        raise HTTPException(status_code=400, detail="该问题已解决，无法再回答")
    
    try:
        answer_create = schemas.AnswerCreate(content=content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
    db_answer = models.Answer(
        content=answer_create.content,
        author_id=current_user.id,
        question_id=question_id
    )
    db.add(db_answer)
    
    question.answer_count += 1
    db.commit()
    
    return RedirectResponse(url=f"/question/{question_id}", status_code=status.HTTP_302_FOUND)

@app.post("/answer/{answer_id}/accept")
async def accept_answer(
    answer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_active_user)
):
    answer = db.query(models.Answer).filter(models.Answer.id == answer_id).first()
    if not answer:
        raise HTTPException(status_code=404, detail="回答不存在")
    
    question = db.query(models.Question).filter(models.Question.id == answer.question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="问题不存在")
    
    if question.author_id != current_user.id:
        raise HTTPException(status_code=403, detail="只有问题发布者才能采纳答案")
    
    if question.is_solved:
        raise HTTPException(status_code=400, detail="该问题已有采纳答案")
    
    answer.is_accepted = True
    question.is_solved = True
    question.accepted_answer_id = answer.id
    
    if answer.author_id != question.author_id:
        answer_author = db.query(models.User).filter(models.User.id == answer.author_id).first()
        if answer_author:
            answer_author.reputation += 10
    
    db.commit()
    
    return RedirectResponse(url=f"/question/{question.id}", status_code=status.HTTP_302_FOUND)

@app.post("/answer/{answer_id}/like")
async def like_answer(
    answer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_active_user)
):
    answer = db.query(models.Answer).filter(models.Answer.id == answer_id).first()
    if not answer:
        raise HTTPException(status_code=404, detail="回答不存在")
    
    if answer.author_id == current_user.id:
        raise HTTPException(status_code=400, detail="不能给自己的回答点赞")
    
    existing_like = db.query(models.AnswerLike).filter(
        models.AnswerLike.user_id == current_user.id,
        models.AnswerLike.answer_id == answer_id
    ).first()
    
    if existing_like:
        raise HTTPException(status_code=400, detail="您已经点赞过了")
    
    new_like = models.AnswerLike(user_id=current_user.id, answer_id=answer_id)
    db.add(new_like)
    
    answer.like_count += 1
    
    answer_author = db.query(models.User).filter(models.User.id == answer.author_id).first()
    if answer_author:
        answer_author.reputation += 1
    
    db.commit()
    
    return RedirectResponse(url=f"/question/{answer.question_id}", status_code=status.HTTP_302_FOUND)

@app.get("/profile", response_class=HTMLResponse)
async def profile(
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_active_user)
):
    user_response = schemas.UserResponse(
        id=current_user.id,
        email=current_user.email,
        reputation=current_user.reputation,
        created_at=current_user.created_at
    )
    
    questions = db.query(models.Question).filter(
        models.Question.author_id == current_user.id
    ).order_by(desc(models.Question.created_at)).all()
    
    question_list = []
    for q in questions:
        question_list.append(schemas.QuestionResponse(
            id=q.id,
            title=q.title,
            description=q.description,
            author_id=q.author_id,
            author_email=current_user.email,
            created_at=q.created_at,
            view_count=q.view_count,
            answer_count=q.answer_count,
            like_count=q.like_count,
            is_solved=q.is_solved
        ))
    
    answers = db.query(models.Answer).filter(
        models.Answer.author_id == current_user.id
    ).order_by(desc(models.Answer.created_at)).all()
    
    answer_list = []
    for a in answers:
        question = db.query(models.Question).filter(models.Question.id == a.question_id).first()
        answer_list.append({
            "id": a.id,
            "question_title": question.title if question else "问题已删除",
            "question_id": a.question_id,
            "content": a.content[:100] + "..." if len(a.content) > 100 else a.content,
            "like_count": a.like_count,
            "is_accepted": a.is_accepted,
            "created_at": a.created_at
        })
    
    return templates.TemplateResponse(
        "profile.html",
        {
            "request": request,
            "current_user": current_user,
            "user_info": user_response,
            "questions": question_list,
            "answers": answer_list
        }
    )
