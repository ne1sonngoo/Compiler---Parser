
from enum import Enum
from parser import SymbolTableData, NewLabelGenerator, Type

class ASTNode:
    def __init__(self):
        self.node_type = None
        self.vr = None # Virtual Register assigned to this node

    def linearize(self) -> list[str]:
        """
        Generates a list of three-address instructions for this node and its children.
        This method needs to be implemented by each concrete AST node class.
        """
        raise NotImplementedError(f"Linearize method not implemented for {self.__class__.__name__}")

class ASTLeafNode(ASTNode):
    def __init__(self, value: str):
        super().__init__()
        self.value = value

class ASTNumNode(ASTLeafNode):
    def __init__(self, value: str):
        super().__init__(value)
        # Determine the type based on the presence of a decimal point
        if "." in value:
            self.node_type = Type.FLOAT
        else:
            self.node_type = Type.INT

    def linearize(self):
        # For a number node, the instruction is to load the value into its virtual register
        # Need to use the correct member .i or .f and int2vr/float2vr helper functions
        if self.node_type == Type.INT:
            # Use int2vr and access the .i member
            return [f"{self.vr}.i = int2vr({self.value}).i;"]
        else: # Type.FLOAT
            # Use float2vr and access the .f member
            return [f"{self.vr}.f = float2vr({self.value}).f;"]


class ASTVarIDNode(ASTLeafNode):
    def __init__(self, value: str, value_type: Type, new_name: str):
        super().__init__(value)
        self.node_type = value_type # Type inferred from symbol table
        self.new_name = new_name # The new generated name for the variable

    def linearize(self):
        # For a variable ID, load its value using its new name into its virtual register
        # Need to use the correct member (.i or .f)
        if self.node_type == Type.INT:
            return [f"{self.vr}.i = {self.new_name}.i;"]
        else: # Type.FLOAT
            return [f"{self.vr}.f = {self.new_name}.f;"]


class ASTIOIDNode(ASTLeafNode):
    def __init__(self, value: str, value_type: Type, new_name: str): 
        super().__init__(value)
        self.node_type = value_type # Type inferred from symbol table
        self.new_name = new_name # The new generated name for the IO variable (from symbol table)


    def linearize(self):
        # For an IO ID, load its value into its virtual register
        # Treat similar to VarID for loading into VR
        if self.node_type == Type.INT:
            return [f"{self.vr}.i = {self.new_name}.i;"]
        else: # Type.FLOAT
            return [f"{self.vr}.f = {self.new_name}.f;"]


class ASTBinOpNode(ASTNode):
    def __init__(self, l, r, op_symbol: str):
        super().__init__()
        self.l_child = l # Left child AST node
        self.r_child = r # Right child AST node
        self.op_symbol = op_symbol # The symbol representing the operation

    def linearize(self):
        # Linearize children first
        code = []
        code += self.l_child.linearize()
        code += self.r_child.linearize()

        # Map operator symbols and types to class IR instructions
        op_map = {
            '+': {Type.INT: 'addi', Type.FLOAT: 'addf'},
            '-': {Type.INT: 'subi', Type.FLOAT: 'subf'},
            '*': {Type.INT: 'multi', Type.FLOAT: 'multf'}, 
            '/': {Type.INT: 'divi', Type.FLOAT: 'divf'},
            '==': {Type.INT: 'eqi', Type.FLOAT: 'eqf'},
            '<': {Type.INT: 'lti', Type.FLOAT: 'ltf'},
        }

        # Determine the correct instruction based on the node inferred type
        # For comparison ops, the result is always INT boolean stored in .i
        if self.op_symbol in ('==', '<'):
             op = op_map[self.op_symbol][self.l_child.node_type] # Use child type for comparison funct
             # Comparison functions return virtual_reg, access the .i member for the boolean result
             code.append(f"{self.vr}.i = {op}({self.l_child.vr}, {self.r_child.vr}).i;")
        else: # Arithmetic ops
            op = op_map[self.op_symbol][self.node_type] # Use node type for arithmetic func
            # Need to use the correct member (.i or .f) for the result
            member = '.i' if self.node_type == Type.INT else '.f'
            # Arithmetic functions return virtual_reg, access the appropriate member
            code.append(f"{self.vr}{member} = {op}({self.l_child.vr}, {self.r_child.vr}){member};")

        return code

class ASTPlusNode(ASTBinOpNode):
    def __init__(self, l, r): super().__init__(l, r, "+")

class ASTMinusNode(ASTBinOpNode):
    def __init__(self, l, r): super().__init__(l, r, "-")

class ASTMultNode(ASTBinOpNode):
    def __init__(self, l, r): super().__init__(l, r, "*")

class ASTDivNode(ASTBinOpNode):
    def __init__(self, l, r): super().__init__(l, r, "/")

class ASTEqNode(ASTBinOpNode):
    def __init__(self, l, r):
        super().__init__(l, r, "==")
        self.node_type = Type.INT # Comparison results in an integer 
        # Linearize method is now in the parent ASTBinOpNode

class ASTLtNode(ASTBinOpNode):
    def __init__(self, l, r):
        super().__init__(l, r, "<")
        self.node_type = Type.INT # Comparison results in an integer )
        # Linearize method is now in the parent ASTBinOpNode


class ASTUnOpNode(ASTNode):
    def __init__(self, child, op_name: str):
        super().__init__()
        self.child = child # The child AST node
        self.op_name = op_name # The name of the unary operation

    def linearize(self):
        # Linearize the child first
        code = self.child.linearize()
        # Generate the three-address instruction for the unary operation
        # Type conversion ops (int2float, float2int) are special functions
        if self.op_name == "int2float":
             # vr_int2float function returns virtual_reg, access the .f member
             code.append(f"{self.vr}.f = vr_int2float({self.child.vr}).f;")
        elif self.op_name == "float2int":
             # vr_float2int function returns virtual_reg, access the .i member
             code.append(f"{self.vr}.i = vr_float2int({self.child.vr}).i;")
        else:
             raise NotImplementedError(f"Linearization not implemented for unary op: {self.op_name}")
        return code

class ASTIntToFloatNode(ASTUnOpNode):
    def __init__(self, child):
        super().__init__(child, "int2float")
        self.node_type = Type.FLOAT # The result of the conversion is float
        # Linearize method is in the parent ASTUnOpNode

class ASTFloatToIntNode(ASTUnOpNode):
    def __init__(self, child):
        super().__init__(child, "float2int")
        self.node_type = Type.INT # The result of the conversion is int
        # Linearize method is in the parent ASTUnOpNode


class ASTStatementNode(ASTNode):
    def __init__(self):
        super().__init__()
        self.node_type = None
        self.vr = None

    # Statement nodes don't return a VR, they return a list of instructions
    # Override the default linearize signature if desired for clarity, but
    # the base ASTNode.linearize returns List[str] which works.


class ASTDeclarationStatementNode(ASTStatementNode):
    def __init__(self, var_name: str, var_type: Type, new_name: str):
        super().__init__()
        self.var_name = var_name
        self.var_type = var_type
        self.new_name = new_name

    def linearize(self):
        # Declarations don't generate instructions in class IR.
        return []

class ASTAssignmentStatementNode(ASTStatementNode):
    def __init__(self, var_info: SymbolTableData, expr_node: ASTNode):
        super().__init__()
        self.var_info = var_info # SymbolTableData for the variable being assigned to
        self.expr_node = expr_node # The expression being assigned

    def linearize(self):
        # Linearize the expression first
        code = self.expr_node.linearize()
        # Assign the result of the expression (in expr_node.vr) to the variable's new name
        # Need to use the correct member (.i or .f) and add a semicolon
        if self.var_info.get_data_type() == Type.INT:
             code.append(f"{self.var_info.get_new_name()}.i = {self.expr_node.vr}.i;")
        else: # Type.FLOAT
             code.append(f"{self.var_info.get_new_name()}.f = {self.expr_node.vr}.f;")
        return code

class ASTIfElseStatementNode(ASTStatementNode):
    def __init__(self, cond_node: ASTNode, then_block: list[ASTNode], else_block: list[ASTNode], label_gen: NewLabelGenerator):
        super().__init__()
        self.cond_node = cond_node
        self.then_block = then_block
        self.else_block = else_block
        self.label_gen = label_gen
        self.else_label = self.label_gen.mk()
        self.end_label = self.label_gen.mk()

    def linearize(self):
        code = []
        # Linearize the condition
        code += self.cond_node.linearize()
        # If condition is false, jump to the else block needs C++ if/goto syntax
        # Condition result is always INT (boolean) stored in .i
        code.append(f"if (!{self.cond_node.vr}.i) goto {self.else_label};")
        # Linearize the then block
        for stmt in self.then_block:
            code += stmt.linearize()
        # After the then block, jump to the end of the if else needs C++ goto syntax
        code.append(f"goto {self.end_label};")
        # Label for the else block needs C++ label syntax identifier followed by colon
        code.append(f"{self.else_label}:")
        # Linearize the else block
        for stmt in self.else_block:
            code += stmt.linearize()
        # Label for the end of the if else  needs C++ label syntax
        code.append(f"{self.end_label}:")
        return code

class ASTBlockStatementNode(ASTStatementNode):
    def __init__(self, statements: list[ASTNode]):
        super().__init__()
        self.statements = statements

    def linearize(self):
        code = []
        # Linearize each statement in the block
        for stmt in self.statements:
            code += stmt.linearize()
        return code

class ASTForStatementNode(ASTStatementNode):
    def __init__(self, init_stmt: ASTNode, cond_node: ASTNode, step_stmt: ASTNode, body_block: list[ASTNode], label_gen: NewLabelGenerator):
        super().__init__()
        self.init_stmt = init_stmt
        self.cond_node = cond_node
        self.step_stmt = step_stmt
        self.body_block = body_block
        self.label_gen = label_gen
        self.start_label = self.label_gen.mk()
        self.end_label = self.label_gen.mk()

    def linearize(self):
        code = []
        # Linearize the initialization statement
        code += self.init_stmt.linearize()
        # Label for the start of the loop needs C++ label syntax
        code.append(f"{self.start_label}:")
        # Linearize the condition
        code += self.cond_node.linearize()
        # If condition is false, jump to the end of the loop needs C++ if/goto syntax
        # Condition result is always INT boolean stored in .i
        code.append(f"if (!{self.cond_node.vr}.i) goto {self.end_label};")
        # Linearize the loop body
        for stmt in self.body_block:
            code += stmt.linearize()
        # Linearize the step statement
        code += self.step_stmt.linearize()
        # Jump back to the start of the loop needs C++ goto syntax
        code.append(f"goto {self.start_label};")
        # Label for the end of the loop needs C++ label syntax
        code.append(f"{self.end_label}:")
        return code