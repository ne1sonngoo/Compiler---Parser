from scanner import Scanner, Token, Lexeme
from enum import Enum
from typing import List, Tuple, Optional

class Type(Enum):
    INT = 1  # Integer
    FLOAT = 2 # Floating-point

class IDType(Enum):
    IO  = 1  
    VAR = 2  

class SymbolTableData:
    def __init__(self, original_name: str, id_type: IDType, data_type: Type, new_name: str):
        self.original_name = original_name 
        self.id_type    = id_type          
        self.data_type  = data_type        
        self.new_name   = new_name         

    # Get data type
    def get_data_type(self): return self.data_type
    # Get new internal name
    def get_new_name(self):  return self.new_name
    # Get original source name
    def get_original_name(self): return self.original_name

class SymbolTable:
    # Stack of scopes (dictionaries)
    def __init__(self):
        self.stack = [{}] # Global scope

    # Add identifier to current scope
    def insert(self, ID, id_type, data_type, new_name):
        self.stack[-1][ID] = SymbolTableData(ID, id_type, data_type, new_name)

    # Lookup identifier in scopes (innermost to outermost)
    def lookup(self, ID):
        for s in reversed(self.stack):
            if ID in s:
                return s[ID] # Found
        return None # Not found

    # Enter a new scope
    def push_scope(self): self.stack.append({})
    # Exit current scope
    def pop_scope(self):  self.stack.pop()

# Generates unique labels
class NewLabelGenerator:
    # Counter for labels
    def __init__(self): self.c = 0
    # Make a new label name
    def mk(self): l = f"label{self.c}"; self.c+=1; return l

# Generates unique internal names for variables/parameters
class NewNameGenerator:
    # Counter and list of names
    def __init__(self):
        self.c=0
        self.new_names = [] # List of generated names
    # Make a new internal name
    def mk(self):
        n=f"_n{self.c}"
        self.new_names.append(n)
        self.c+=1
        return n

# Allocates virtual register names
class VRAllocator():
    # Counter for VRs
    def __init__(self) -> None:
        self.counter = 0

    # Make a new VR name
    def mk_new_vr(self) -> str:
        vr = "vr" + str(self.counter)
        self.counter += 1
        return vr

    # Get declarations for all allocated VRs
    def declare_variables(self) -> List[str]:
        decls: List[str] = []
        for i in range(self.counter):
            decls.append(f"virtual_reg vr{i};") 
        return decls
import class_ast as ast
from class_ast import *



# Builds AST from tokens, generates three-address code
class Parser:
    # Initialize with scanner and tools
    def __init__(self, scanner: Scanner):
        self.scanner = scanner # Token source
        self.to_match= None # Next expected token
        self.function_args: List[Tuple[str,str]] = [] # Function parameters (name, type string)
        self.processed_io_args_info: List[Tuple[str, Type, str]] = [] # Detailed IO info
        self.symbol_table = SymbolTable() # Scope and ID management
        self.vra = VRAllocator() # VR allocation
        self.nng = NewNameGenerator() # Internal name generation
        self.nlg = NewLabelGenerator() # Label generation
        self.function_name = "" # Function name being parsed

    # Main parse entry point
    def parse(self, s: str) -> List[str]:
        self.scanner.input_string(s) # Give source to scanner
        self.to_match = self.scanner.token() # Get first token

        # Reset tools for fresh parse
        self.vra = VRAllocator()
        self.nng = NewNameGenerator()
        self.nlg = NewLabelGenerator()
        self.processed_io_args_info.clear()
        self.function_args.clear()
        self.symbol_table = SymbolTable()

        prog_instructions = self.parse_function() # Start parsing function

        # Error if tokens remain after function parse
        if self.to_match is not None:
            line = self.scanner.get_lineno() if hasattr(self.scanner, 'get_lineno') else 'unknown'
            raise Exception(f"Parse error: Unexpected token '{self.to_match.value}' of type {self.to_match.token} at line {line} after parsing.")
        return prog_instructions # Return generated IR

    # Get token type from Lexeme
    def get_id(self, lex):
        return lex.token if lex else None

    # Consume current token if it matches expected type
    def eat(self, tok):
        current_token_obj = self.to_match
        current_token_type = self.get_id(current_token_obj)

        # Check for match
        if current_token_type != tok:
            line = self.scanner.get_lineno() if hasattr(self.scanner, 'get_lineno') else 'unknown'
            val = current_token_obj.value if current_token_obj else "EOF"
            raise Exception(f"Parse error on line {line}: Expected {tok}, got {current_token_type} (value: '{val}')")

        # Move to next token
        if tok is not None:
            try:
                self.to_match = self.scanner.token()
            except Exception as e:
                raise Exception(f"Scanner error during eat: {e}")


    # Parse function definition (header and body)
    def parse_function(self) -> List[str]:
        self.processed_io_args_info.clear()
        self.symbol_table.push_scope() # New scope for function body

        self.parse_function_header() # Parse signature

        # Generate prologue: load IOs into VRs
        prologue_code: List[str] = []
        for orig_name, type_enum, new_name_for_arg in self.processed_io_args_info:
            if type_enum == Type.INT:
                prologue_code.append(f"{new_name_for_arg}.i = int2vr({orig_name}).i;")
            elif type_enum == Type.FLOAT:
                prologue_code.append(f"{new_name_for_arg}.f = float2vr({orig_name}).f;")

        self.eat(Token.LBRACE) # Expect '{'
        body_statements_ast: List[ast.ASTNode] = self.parse_statement_list() # Parse body statements
        self.eat(Token.RBRACE) # Expect '}'

        # Generate epilogue: store VRs back to IOs
        epilogue_code: List[str] = []
        for orig_name, type_enum, new_name_for_arg in self.processed_io_args_info:
            if type_enum == Type.INT:
                epilogue_code.append(f"{orig_name} = vr2int({new_name_for_arg});")
            elif type_enum == Type.FLOAT:
                epilogue_code.append(f"{orig_name} = vr2float({new_name_for_arg});")

        self.symbol_table.pop_scope() # Exit function scope

        # Linearize body statements
        function_body_code: List[str] = []
        for stmt_node in body_statements_ast:
            function_body_code.extend(stmt_node.linearize())

        # Combine all code parts
        final_code = prologue_code + function_body_code + epilogue_code
        return final_code

    # Parse function signature (void, name, args)
    def parse_function_header(self) -> None:
        self.eat(Token.VOID) # Expect 'void'
        if self.to_match is None or self.to_match.token != Token.ID:
            raise Exception(f"Parse error: Expected function name (ID), got {self.to_match}")
        self.function_name = self.to_match.value # Store name
        self.eat(Token.ID) # Consume name
        self.eat(Token.LPAR) # Expect '('

        source_order_args = self.parse_arg_list() # Parse args

        # Reverse args for IR compiler signature
        self.function_args = list(reversed(source_order_args))

        self.eat(Token.RPAR) # Expect ')'

    # Parse function parameter list
    def parse_arg_list(self) -> List[Tuple[str,str]]:
        if self.get_id(self.to_match) == Token.RPAR: return [] # Empty list
        arg_name_type_str = self.parse_arg() # Parse first arg
        args_list = [arg_name_type_str]
        while self.get_id(self.to_match) == Token.COMMA: # More args?
            self.eat(Token.COMMA) # Consume ','
            args_list.append(self.parse_arg()) # Parse next arg
        return args_list # Return list

    # Parse a single function parameter (e.g., 'int &x')
    def parse_arg(self) -> Tuple[str,str]:
        arg_type: Type # Internal type
        arg_type_str: str # Type string for C++

        # Determine type (int or float)
        if self.get_id(self.to_match) == Token.FLOAT:
            self.eat(Token.FLOAT); arg_type = Type.FLOAT; arg_type_str = "float"
        elif self.get_id(self.to_match) == Token.INT:
            self.eat(Token.INT); arg_type = Type.INT; arg_type_str = "int"
        else:
            raise Exception(f"Parse error: Expected type (INT or FLOAT) for argument, got {self.to_match}")

        self.eat(Token.AMP) # Expect '&'

        # Expect parameter name (ID)
        if self.to_match is None or self.to_match.token != Token.ID:
            raise Exception(f"Parse error: Expected argument name (ID), got {self.to_match}")
        original_name = self.to_match.value # Store original name
        self.eat(Token.ID) # Consume name

        new_internal_name = self.nng.mk() # Generate internal name
        # Add to symbol table (IO type)
        self.symbol_table.insert(original_name, IDType.IO, arg_type, new_internal_name)
        # Store IO info for prologue/epilogue
        self.processed_io_args_info.append((original_name, arg_type, new_internal_name))

        return (original_name, arg_type_str) # Return name and type string

    # Parse list of statements in a block
    def parse_statement_list(self) -> List[ast.ASTNode]:
        statements: List[ast.ASTNode] = []
        # Loop while token starts a statement
        while self.get_id(self.to_match) in (Token.INT, Token.FLOAT, Token.ID, Token.IF, Token.LBRACE, Token.FOR):
            statements.append(self.parse_statement()) # Parse statement, add node
        return statements # Return list of statement nodes

    # Parse a single statement
    def parse_statement(self) -> ast.ASTNode:
        tok = self.get_id(self.to_match)
        if tok in (Token.INT, Token.FLOAT): return self.parse_declaration_statement() 
        if tok == Token.ID: return self.parse_assignment_statement()                
        if tok == Token.IF: return self.parse_if_else_statement()                    
        if tok == Token.LBRACE: return self.parse_block_statement()               
        if tok == Token.FOR: return self.parse_for_statement()                  

        # Error for unexpected token
        val = self.to_match.value if self.to_match else "EOF"
        line = self.scanner.get_lineno() if hasattr(self.scanner, 'get_lineno') else 'unknown'
        raise Exception(f"Statement parse error: Unexpected token '{val}' of type {tok} on line {line}")

    # Parse variable declaration (e.g., 'int x;')
    def parse_declaration_statement(self) -> ast.ASTNode:
        var_type: Type
        # Determine type
        if self.get_id(self.to_match) == Token.INT:
            self.eat(Token.INT); var_type = Type.INT
        elif self.get_id(self.to_match) == Token.FLOAT:
            self.eat(Token.FLOAT); var_type = Type.FLOAT
        else:
            raise Exception(f"Parse error: Expected INT or FLOAT for declaration, got {self.get_id(self.to_match)}")

        # Expect variable name (ID)
        if self.to_match is None or self.to_match.token != Token.ID:
            raise Exception("Parse error: Expected variable name (ID) for declaration.")
        name = self.to_match.value # Store original name
        self.eat(Token.ID) # Consume name

        new_name = self.nng.mk() # Generate internal name
        # Check for redeclaration in current scope
        if name in self.symbol_table.stack[-1]:
             raise Exception(f"Parse error: Variable '{name}' already declared in current scope.")
        # Add to symbol table (VAR type)
        self.symbol_table.insert(name, IDType.VAR, var_type, new_name)
        self.eat(Token.SEMI) # Expect ';'
        return ast.ASTDeclarationStatementNode(name, var_type, new_name) # Return AST node

    # Parse assignment statement (e.g., 'x = 10;')
    # eat_semi flag for for loop step
    def parse_assignment_statement(self, eat_semi: bool =True) -> ast.ASTNode:
        # Expect variable name (ID)
        if self.to_match is None or self.to_match.token != Token.ID:
            raise Exception("Parse error: Expected variable name (ID) for assignment.")
        id_name = self.to_match.value # Store original name

        var_info = self.symbol_table.lookup(id_name) # Lookup variable info
        if not var_info:
            raise Exception(f"Parse error: Undeclared variable '{id_name}' used in assignment.") # Error if undeclared

        self.eat(Token.ID) # Consume ID
        self.eat(Token.ASSIGN) # Expect '='
        expr_node = self.parse_expr() # Parse right-hand expression

        if eat_semi:
            self.eat(Token.SEMI) # Expect ';'

        # Type inference and conversion for expression
        expr_node = self._infer(expr_node, var_info.get_data_type())
        # Allocate VRs for expression AST
        self._alloc_vrs(expr_node)

        return ast.ASTAssignmentStatementNode(var_info, expr_node) # Return AST node

    # Parse if-else statement
    def parse_if_else_statement(self) -> ast.ASTNode:
        self.eat(Token.IF); self.eat(Token.LPAR) # Expect 'if', '('
        cond_node = self.parse_expr() # Parse condition
        self.eat(Token.RPAR) # Expect ')'

        # Infer condition type (INT/boolean) and allocate VRs
        cond_node = self._infer(cond_node, Type.INT)
        self._alloc_vrs(cond_node)

        then_block_node = self.parse_statement() # Parse 'then' block

        else_block_node: Optional[ast.ASTNode] = None
        if self.get_id(self.to_match) == Token.ELSE: # Check for 'else'
            self.eat(Token.ELSE) # Consume 'else'
            else_block_node = self.parse_statement() # Parse 'else' block

        then_stmts = [then_block_node] # Wrap in list
        else_stmts = [else_block_node] if else_block_node else [] # Wrap in list or empty

        return ast.ASTIfElseStatementNode(cond_node, then_stmts, else_stmts, self.nlg) # Return AST node

    # Parse block statement ({...})
    def parse_block_statement(self) -> ast.ASTNode:
        self.eat(Token.LBRACE) # Expect '{'
        self.symbol_table.push_scope() # New scope for block
        statements = self.parse_statement_list() # Parse statements in block
        self.symbol_table.pop_scope() # Exit block scope
        self.eat(Token.RBRACE) # Expect '}'
        return ast.ASTBlockStatementNode(statements) # Return AST node

    # Parse for loop
    def parse_for_statement(self) -> ast.ASTNode:
        self.eat(Token.FOR); self.eat(Token.LPAR) # Expect 'for', '('

        init_stmt_node = self.parse_assignment_statement(eat_semi=True) # Parse init (with ';')

        cond_node = self.parse_expr() # Parse condition
        self.eat(Token.SEMI) # Expect ';'
        # Infer condition type (INT/boolean) and allocate VRs
        cond_node = self._infer(cond_node, Type.INT)
        self._alloc_vrs(cond_node)

        step_stmt_node = self.parse_assignment_statement(eat_semi=False) # Parse step (no ';')
        self.eat(Token.RPAR) # Expect ')'

        body_stmt_node = self.parse_statement() # Parse loop body

        return ast.ASTForStatementNode(init_stmt_node, cond_node, step_stmt_node, [body_stmt_node], self.nlg) # Return AST node

    # Parse expression (equality)
    def parse_expr(self) -> ast.ASTNode:
        node = self.parse_comp() # Start with comparison
        return self.parse_expr2(node) # Handle equality

    # Helper for chained equality
    def parse_expr2(self, left: ast.ASTNode) -> ast.ASTNode:
        if self.get_id(self.to_match) == Token.EQ: # If '=='
            self.eat(Token.EQ) # Consume '=='
            right = self.parse_comp() # Parse right side
            node = ast.ASTEqNode(left, right) # Create Eq node
            return self.parse_expr2(node) # Continue for more '=='
        return left # No '==', return current node

    # Parse comparison (less than)
    def parse_comp(self) -> ast.ASTNode:
        node = self.parse_factor() # Start with factor
        return self.parse_comp2(node) # Handle less than

    # Helper for chained less than
    def parse_comp2(self, left: ast.ASTNode) -> ast.ASTNode:
        if self.get_id(self.to_match) == Token.LT: # If '<'
            self.eat(Token.LT) # Consume '<'
            right= self.parse_factor() # Parse right side
            node = ast.ASTLtNode(left, right) # Create Lt node
            return self.parse_comp2(node) # Continue for more '<'
        return left # No '<', return current node

    # Parse factor (addition/subtraction)
    def parse_factor(self) -> ast.ASTNode:
        node = self.parse_term() # Start with term
        return self.parse_factor2(node) # Handle addition/subtraction

    # Helper for chained addition/subtraction
    def parse_factor2(self, left: ast.ASTNode) -> ast.ASTNode:
        tok=self.get_id(self.to_match)
        if tok==Token.PLUS: # If '+'
            self.eat(Token.PLUS) # Consume '+'
            r=self.parse_term(); node=ast.ASTPlusNode(left,r) # Parse right, create Plus node
            return self.parse_factor2(node) # Continue
        if tok==Token.MINUS: # If '-'
            self.eat(Token.MINUS) # Consume '-'
            r=self.parse_term(); node=ast.ASTMinusNode(left,r) # Parse right, create Minus node
            return self.parse_factor2(node) # Continue
        return left # No +/-

    # Parse term (multiplication/division)
    def parse_term(self) -> ast.ASTNode:
        node = self.parse_unit() # Start with unit
        return self.parse_term2(node) # Handle multiplication/division

    # Helper for chained multiplication/division
    def parse_term2(self, left: ast.ASTNode) -> ast.ASTNode:
        tok=self.get_id(self.to_match)
        if tok==Token.MUL: # If '*'
            self.eat(Token.MUL) # Consume '*'
            r=self.parse_unit(); node=ast.ASTMultNode(left,r) # Parse right, create Mult node
            return self.parse_term2(node) # Continue
        if tok==Token.DIV: # If '/'
            self.eat(Token.DIV) # Consume '/'
            r=self.parse_unit(); node=ast.ASTDivNode(left,r) # Parse right, create Div node
            return self.parse_term2(node) # Continue
        return left # No */

    # Parse unit (number, ID, or parenthesized expr)
    def parse_unit(self) -> ast.ASTNode:
        tok=self.get_id(self.to_match)
        if tok==Token.NUM: # If number
            if self.to_match is None: raise Exception("Reached EOF expecting NUM.")
            val=self.to_match.value; self.eat(Token.NUM) # Consume number
            return ast.ASTNumNode(val) # Create Num node

        if tok==Token.ID: # If identifier
            if self.to_match is None: raise Exception("Reached EOF expecting ID.")
            name=self.to_match.value # Get name
            info=self.symbol_table.lookup(name) # Lookup in symbol table
            if not info:
                raise Exception(f"Parse error: Undeclared identifier '{name}'.") # Error if undeclared
            self.eat(Token.ID) # Consume ID

            # Create node based on ID type (IO or VAR)
            if info.id_type == IDType.IO:
                return ast.ASTIOIDNode(name, info.get_data_type(), info.get_new_name()) # IO ID node
            else: # IDType.VAR
                return ast.ASTVarIDNode(name, info.get_data_type(), info.get_new_name()) # Var ID node

        if tok==Token.LPAR: # If '('
            self.eat(Token.LPAR) # Consume '('
            node = self.parse_expr() # Parse expression inside
            self.eat(Token.RPAR) # Expect ')'
            return node # Return expr node

        # Error for unexpected token
        val = self.to_match.value if self.to_match else "EOF"
        line = self.scanner.get_lineno() if hasattr(self.scanner, 'get_lineno') else 'unknown'
        raise Exception(f"Unit parse error: Unexpected token '{val}' of type {tok} on line {line}")

    # Type inference and conversion insertion
    def _infer(self, node: ast.ASTNode, target_overall_type: Type) -> ast.ASTNode:
        if node is None: raise ValueError("Node cannot be None in _infer")

        # Leaf nodes already typed
        if isinstance(node, ast.ASTLeafNode): pass

        # Binary ops
        elif isinstance(node, ast.ASTBinOpNode):
            if node.l_child is None or node.r_child is None:
                raise ValueError("Binary op children cannot be None")
            # Infer children recursively
            node.l_child = self._infer(node.l_child, node.l_child.node_type if node.l_child.node_type else target_overall_type)
            node.r_child = self._infer(node.r_child, node.r_child.node_type if node.r_child.node_type else target_overall_type)

            # Arithmetic ops (+,-,*,/)
            if isinstance(node, (ast.ASTPlusNode, ast.ASTMinusNode, ast.ASTMultNode, ast.ASTDivNode)):
                op_type = Type.FLOAT if (node.l_child.node_type == Type.FLOAT or node.r_child.node_type == Type.FLOAT) else Type.INT
                node.node_type = op_type # Set result type

                # Insert INT to FLOAT conversion if needed
                if node.l_child.node_type != op_type and op_type == Type.FLOAT:
                    node.l_child = ast.ASTIntToFloatNode(node.l_child)
                    self._alloc_vrs(node.l_child)
                if node.r_child.node_type != op_type and op_type == Type.FLOAT:
                    node.r_child = ast.ASTIntToFloatNode(node.r_child)
                    self._alloc_vrs(node.r_child)

            # Comparison ops (==,<)
            elif isinstance(node, (ast.ASTEqNode, ast.ASTLtNode)):
                # Common type for comparison (float if either is float)
                common_comp_type = Type.FLOAT if (node.l_child.node_type == Type.FLOAT or node.r_child.node_type == Type.FLOAT) else Type.INT

                # Insert INT to FLOAT conversion if needed for comparison
                if node.l_child.node_type != common_comp_type and common_comp_type == Type.FLOAT:
                    node.l_child = ast.ASTIntToFloatNode(node.l_child)
                    self._alloc_vrs(node.l_child)
                if node.r_child.node_type != common_comp_type and common_comp_type == Type.FLOAT:
                    node.r_child = ast.ASTIntToFloatNode(node.r_child)
                    self._alloc_vrs(node.r_child)

                node.node_type = Type.INT # Comparison result is INT

        # Unary ops (conversions)
        elif isinstance(node, ast.ASTUnOpNode):
            if node.child is None: raise ValueError("Unary op child cannot be None")
            # Infer child type. UnOpNode sets its own result type.
            node.child = self._infer(node.child, node.child.node_type if node.child.node_type else target_overall_type)

        # Final conversion if node type doesn't match overall target
        if node.node_type != target_overall_type:
            if node.node_type == Type.INT and target_overall_type == Type.FLOAT:
                original_node_vr = node.vr
                node = ast.ASTIntToFloatNode(node) # Insert INT to FLOAT
                node.vr = original_node_vr
                self._alloc_vrs(node) # Allocate VR for new node
            elif node.node_type == Type.FLOAT and target_overall_type == Type.INT:
                original_node_vr = node.vr
                node = ast.ASTFloatToIntNode(node) # Insert FLOAT to INT
                node.vr = original_node_vr
                self._alloc_vrs(node) # Allocate VR for new node
        return node # Return node (possibly with conversion)

    # Allocate virtual registers to AST nodes
    def _alloc_vrs(self, node: Optional[ast.ASTNode]) -> None:
        if node is None: return

        # Allocate VR for nodes that produce a value
        if isinstance(node, (ast.ASTLeafNode, ast.ASTBinOpNode, ast.ASTUnOpNode)):
            if node.vr is None:
                 node.vr = self.vra.mk_new_vr()

        # Traverse children
        if isinstance(node, ast.ASTBinOpNode):
            self._alloc_vrs(node.l_child)
            self._alloc_vrs(node.r_child)
        elif isinstance(node, ast.ASTUnOpNode):
            self._alloc_vrs(node.child)
        # Traverse statement components
        elif isinstance(node, ast.ASTStatementNode):
             if isinstance(node, ast.ASTAssignmentStatementNode):
                 self._alloc_vrs(node.expr_node) # Expression
             elif isinstance(node, ast.ASTIfElseStatementNode):
                 self._alloc_vrs(node.cond_node) # Condition
                 for stmt in node.then_block: self._alloc_vrs(stmt) # Then block
                 for stmt in node.else_block: self._alloc_vrs(stmt) # Else block
             elif isinstance(node, ast.ASTBlockStatementNode):
                  for stmt in node.statements: self._alloc_vrs(stmt) # Statements in block
             elif isinstance(node, ast.ASTForStatementNode):
                  if node.init_stmt: self._alloc_vrs(node.init_stmt) # Init statement
                  self._alloc_vrs(node.cond_node) # Condition
                  if node.step_stmt: self._alloc_vrs(node.step_stmt) # Step statement
                  for stmt in node.body_block: self._alloc_vrs(stmt) # Loop body
             # Declarations don't need VRs themselves