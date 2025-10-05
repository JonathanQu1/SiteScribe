#!/usr/bin/env python3
"""
LangChain Tool Demonstration with OpenAI
Shows how tools work in LangChain with OpenAI models
"""

import os
import datetime
from typing import Dict, Any, List
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Custom tool for getting current date/time
@tool
def get_current_datetime() -> Dict[str, Any]:
    """
    Get the current date and time.

    This tool provides accurate, real-time information about the current date and time.
    Useful when the user asks about today's date, current time, or what day it is.

    Returns:
        Dict containing current date, time, day of week, and timestamp
    """
    now = datetime.datetime.now()

    return {
        "current_date": now.strftime("%Y-%m-%d"),
        "current_time": now.strftime("%H:%M:%S"),
        "day_of_week": now.strftime("%A"),
        "full_datetime": now.isoformat(),
        "timestamp": now.timestamp(),
        "timezone": now.strftime("%Z") or "UTC"
    }

@tool
def calculate_age(birth_year: int, current_year: int = None) -> Dict[str, Any]:
    """
    Calculate age based on birth year.

    Args:
        birth_year: Year of birth
        current_year: Current year (optional, will use actual current year)

    Returns:
        Dict with age calculation
    """
    if current_year is None:
        current_year = datetime.datetime.now().year

    age = current_year - birth_year
    return {
        "birth_year": birth_year,
        "current_year": current_year,
        "age": age,
        "calculation": f"{current_year} - {birth_year} = {age}"
    }

class LangChainToolDemo:
    """Demonstration of LangChain tools with OpenAI"""

    def __init__(self):
        # Initialize OpenAI model
        self.llm = ChatOpenAI(
            model="gpt-4o",
            temperature=0.1,
            max_tokens=512
        )

        # Define available tools
        self.tools = [get_current_datetime, calculate_age]

        # Bind tools to the LLM
        self.llm_with_tools = self.llm.bind_tools(self.tools)

        # System prompt for tool usage
        self.system_prompt = """You are a helpful AI assistant with access to various tools.

When a user asks for current information like the date or time, use the appropriate tool to get accurate, real-time data.

When asked to calculate something specific like age, use the calculation tool.

Always explain what you're doing and use the tool results to provide accurate answers."""

    def demonstrate_without_tools(self):
        """Show what happens without tools"""
        print("=" * 60)
        print("DEMONSTRATION 1: OpenAI LLM Without Tools")
        print("=" * 60)

        query = "What day is it today?"

        # Regular LLM call without tools
        messages = [
            SystemMessage(content="You are a helpful AI assistant."),
            HumanMessage(content=query)
        ]

        print(f"User: {query}")

        try:
            response = self.llm.invoke(messages)
            print(f"LLM: {response.content}")
        except Exception as e:
            print(f"Error: {e}")

        print("\n❌ Problem: LLM cannot access real-time information!")
        print("   It only knows information up to its training cut-off.\n")

    def demonstrate_with_tools(self):
        """Show how tools work in LangChain"""
        print("=" * 60)
        print("DEMONSTRATION 2: OpenAI LLM With Tools (LangChain)")
        print("=" * 60)

        query = "What day is it today?"
        print(f"User: {query}")

        # First, the LLM decides if it needs to use tools
        messages = [
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=query)
        ]

        print("🤖 LLM is thinking...")
        response = self.llm_with_tools.invoke(messages)

        # Check if the LLM wants to use tools
        if response.tool_calls:
            print("🛠️  LLM decided to use tools!")

            # Execute the tool calls
            tool_messages = []
            for tool_call in response.tool_calls:
                print(f"🔧 Executing tool: {tool_call['name']}")

                # Execute the tool based on name
                if tool_call["name"] == "get_current_datetime":
                    tool_result = get_current_datetime.invoke({})
                    print(f"📅 Tool returned: {tool_result}")

                    # Create tool message
                    tool_message = ToolMessage(
                        content=str(tool_result),
                        tool_call_id=tool_call["id"]
                    )
                    tool_messages.append(tool_message)

            # Send tool results back to LLM for final response
            final_messages = messages + [response] + tool_messages
            final_response = self.llm_with_tools.invoke(final_messages)

            print(f"LLM: {final_response.content}")
        else:
            print(f"LLM: {response.content}")

        print("\n✅ Success: With tools, the LLM can access real-time information!\n")

    def demonstrate_multiple_tools(self):
        """Show using multiple tools in sequence"""
        print("=" * 60)
        print("DEMONSTRATION 3: Multiple Tools Usage")
        print("=" * 60)

        query = "First tell me what day it is, then calculate how old I would be if I was born in 1995."
        print(f"User: {query}")

        messages = [
            SystemMessage(content=self.system_prompt),
            HumanMessage(content=query)
        ]

        # First response - LLM will likely call date tool
        response1 = self.llm_with_tools.invoke(messages)

        if response1.tool_calls:
            print("🛠️  First tool call...")
            tool_messages = []

            for tool_call in response1.tool_calls:
                if tool_call["name"] == "get_current_datetime":
                    result = get_current_datetime.invoke({})
                    print(f"📅 Date tool: Today is {result['day_of_week']}, {result['current_date']}")
                elif tool_call["name"] == "calculate_age":
                    args = tool_call.get("args", {})
                    birth_year = args.get("birth_year", 1995)
                    result = calculate_age.invoke({"birth_year": birth_year})
                    print(f"🧮 Age tool: {result['age']} years old")

                tool_message = ToolMessage(
                    content=str(result),
                    tool_call_id=tool_call["id"]
                )
                tool_messages.append(tool_message)

            # Get final response with tool results
            final_messages = messages + [response1] + tool_messages
            final_response = self.llm_with_tools.invoke(final_messages)

            print(f"LLM: {final_response.content}")

        print("\n🚀 Tools enable complex multi-step reasoning!\n")

    def show_tool_information(self):
        """Display information about available tools"""
        print("=" * 60)
        print("AVAILABLE TOOLS")
        print("=" * 60)

        for tool in self.tools:
            print(f"Tool: {tool.name}")
            print(f"Description: {tool.description}")
            print(f"Parameters: {list(tool.args.keys())}")
            print()

    def run_full_demo(self):
        """Run the complete demonstration"""
        print("🚀 LANGCHAIN TOOL DEMONSTRATION WITH OPENAI")
        print("This shows how LangChain enables LLMs to use tools effectively\n")

        # Show available tools
        self.show_tool_information()

        # Demonstrate without tools
        self.demonstrate_without_tools()

        # Demonstrate with tools
        self.demonstrate_with_tools()

        # Demonstrate multiple tools
        self.demonstrate_multiple_tools()

        print("=" * 60)
        print("KEY BENEFITS OF LANGCHAIN TOOLS:")
        print("• Easy tool definition with @tool decorator")
        print("• Automatic tool binding to LLMs")
        print("• Structured tool calling and response handling")
        print("• Real-time access to external data and functions")
        print("• Complex multi-step reasoning capabilities")
        print("=" * 60)

def main():
    """Main function to run the demo"""
    # Check for OpenAI API key
    if not os.getenv("OPENAI_API_KEY"):
        print("❌ Please set OPENAI_API_KEY environment variable")
        print("   You can get an API key from https://platform.openai.com/api-keys")
        return

    try:
        demo = LangChainToolDemo()
        demo.run_full_demo()
    except Exception as e:
        print(f"❌ Demo failed: {e}")
        print("Make sure you have valid OpenAI API credentials")

if __name__ == "__main__":
    main()
